"""Single-pass OpenGL outlines for sphere glyphs and bond tubes.

The ordinary VTK actor still owns the data, opacity, selection and lighting.
Only the OpenGL material and the shared sphere glyph change. No geometry is
generated from the camera and no Python callback runs per frame.
"""

from __future__ import annotations

import os
from contextlib import contextmanager


def _gpu_outlines_enabled() -> bool:
    """Allow an explicit rollback for older drivers without changing preferences."""
    return os.environ.get("MOLEVIA_OUTLINE_BACKEND", "").strip().lower() != "legacy"


def gpu_outlines_available(render_window) -> bool:
    return _gpu_outlines_enabled() and bool(render_window.IsA("vtkOpenGLRenderWindow"))


def _shader_property(actor, mapper_type):
    if not _gpu_outlines_enabled() or not actor.GetMapper().IsA(mapper_type):
        return None
    shader = actor.GetShaderProperty()
    return shader if shader is not None and shader.IsA("vtkOpenGLShaderProperty") else None


def sync_outline_material(actor) -> None:
    """Reapply the shader's invariants after a material or opacity change."""
    kind = getattr(actor, "molevia_gpu_outline", None)
    if not kind:
        return
    prop = actor.GetProperty()
    if not prop.GetLighting():
        # In Flat, preserve VTK's unlit (ambient + diffuse) colour. Lighting
        # enables the view matrix and normals in VTK's generated GLSL.
        prop.SetAmbient(prop.GetAmbient() + prop.GetDiffuse())
        prop.SetDiffuse(0.0)
        prop.SetSpecular(0.0)
        prop.SetInterpolationToPhong()
        prop.LightingOn()
    if kind == "sphere":
        # Glass and per-instance opacity need both intersections of the ray.
        prop.SetBackfaceCulling(prop.GetOpacity() >= 1.0)


def _set_width(actor, width: float) -> None:
    actor.GetShaderProperty().GetFragmentCustomUniforms().SetUniformf("mvInkWidth", width)
    actor.molevia_outline_width = width


@contextmanager
def scaled_outline_widths(actors, scale: int):
    """Match the supersampled/tiled export scale, including transparent captures."""
    saved = []
    try:
        if scale > 1:
            for actor in actors:
                width = getattr(actor, "molevia_outline_width", None)
                if width is not None:
                    saved.append((actor, width))
                    _set_width(actor, width * scale)
        yield
    finally:
        for actor, width in saved:
            _set_width(actor, width)


def copy_outline_material(original, frozen, width: float | None = None) -> None:
    """Isolate the shader and retain the surface type for overlays and exports."""
    if getattr(original, "molevia_gpu_outline", None):
        shader = original.GetShaderProperty()
        cloned = shader.NewInstance()
        cloned.DeepCopy(shader)
        frozen.SetShaderProperty(cloned)
        frozen.molevia_gpu_outline = original.molevia_gpu_outline
        _set_width(frozen, original.molevia_outline_width if width is None else width)


# With a conservative depth bound, supported drivers can reject hidden
# fragments before shading them, even though the shader writes gl_FragDepth.
_CONSERVATIVE_DEPTH = """
#ifdef GL_ARB_conservative_depth
#extension GL_ARB_conservative_depth : enable
layout(depth_greater) out float gl_FragDepth;
#endif
"""

# A 4 x 3 vtkSphereSource is a unit octahedron. Its bounds are exactly those
# of a sphere, including Z (important for clipping and ResetCamera). Rotate
# the four equator vertices into the corners of a camera-facing square. The
# poles become its centre, with opposite winding on the two hemispheres.
_SPHERE_VERTEX = """
    vec3 mvCenter = (MCVCMatrix * GCMCMatrix[3]).xyz;
    float mvRadius = length(GCMCMatrix[0].xyz);
    mvSphere = vec4(mvCenter, mvRadius);
    mat3 mvViewToModel = transpose(mat3(MCVCMatrix));
    vec4 mvCenterClip = MCDCMatrix * GCMCMatrix[3];
    vec4 mvRadiusClip = MCDCMatrix * vec4(mvViewToModel[2] * mvRadius, 0.0);
    mvDepth = vec4(mvCenterClip.zw, mvRadiusClip.zw);
    vec2 mvNearest = mvDepth.xy + mvDepth.zw;
    vec2 mvFarthest = mvDepth.xy - mvDepth.zw;
    vec2 mvCorner = vec2(vertexMC.x - vertexMC.y, vertexMC.x + vertexMC.y);
    bool mvAtEye = mvRadiusClip.w != 0.0 && -mvCenter.z <= mvRadius;
    bool mvOutside = mvFarthest.x <= -mvFarthest.y || mvNearest.x >= mvNearest.y;
    if (mvAtEye && !mvOutside) {
        // Only cover the viewport for spheres whose bounds can reach it.
        vec2 rx = (MCDCMatrix * vec4(mvViewToModel[0] * mvRadius, 0.0)).xy;
        vec2 ry = (MCDCMatrix * vec4(mvViewToModel[1] * mvRadius, 0.0)).xy;
        vec2 extent = abs(rx) + abs(ry) + abs(mvRadiusClip.xy);
        mvOutside = any(greaterThan(abs(mvCenterClip.xy), extent + mvFarthest.y));
    }
    if (mvOutside) {
        mvPoint = vec3(0.0);
        gl_Position = vec4(0.0, 0.0, 2.0, 1.0);
    } else if (mvAtEye) {
        // A sphere crossing the eye plane has no finite projected bounding
        // box. Unproject the viewport corners to rays one radius ahead.
        vec4 ray = MCVCMatrix * (inverse(MCDCMatrix) * vec4(mvCorner, 0.0, 1.0));
        mvPoint = ray.xyz / -ray.z - mvCenter / mvRadius;
        gl_Position = vec4(mvCorner, -1.0, 1.0);
    } else {
        if (mvRadiusClip.w != 0.0) {
            // Solve the horizontal and vertical ray tangencies. A tight projected
            // box saves fill rate for densely overlapping space-filling models.
            float denom = max(1e-6, mvCenter.z * mvCenter.z - mvRadius * mvRadius);
            vec2 extent = -mvCenter.z * sqrt(mvCenter.xy * mvCenter.xy + denom);
            mvCorner = (mvCenter.xy * mvRadius + mvCorner * extent) / denom;
        }
        mvPoint = vec3(mvCorner, 0.0);
        vec3 mvShift = mvViewToModel * (mvPoint * mvRadius);
        gl_Position = mvCenterClip + MCDCMatrix * vec4(mvShift, 0.0);
        // Rasterize at the nearest possible depth, clipped to the near plane.
        gl_Position.z = gl_Position.w * max(-1.0, mvNearest.x / max(mvNearest.y, 1e-6));
    }
"""

# Orient a ray through the interpolated square. In units of the sphere radius
# its closest approach is mvSide. Recover the actual hit depth before VTK's
# depth peeling and picking code, so overlapping atoms and bonds occlude in 3D.
_SPHERE_DEPTH = """
    vec3 mvEye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0)
                                    : normalize(-mvSphere.xyz - mvSphere.w * mvPoint);
    vec3 mvSide = mvPoint - mvEye * dot(mvPoint, mvEye);
    float mvR = length(mvSide);
    float mvGrad = max(1e-6, length(vec2(dFdx(mvR), dFdy(mvR))));
    if (mvR > 1.0) discard;
    float mvSign = gl_FrontFacing ? 1.0 : -1.0;
    vec3 mvHalfChord = mvEye * sqrt(max(0.0, 1.0 - mvR * mvR));
    vec3 mvHit = mvSide + mvSign * mvHalfChord;
    vec2 mvClip = mvDepth.xy + mvDepth.zw * mvHit.z;
    // Opaque glyphs cull the back quad. If the near plane cuts through the
    // sphere, use its far intersection instead. Glass draws both quads.
    if (opacityUniform >= 1.0 && mvClip.x < -mvClip.y) {
        mvSign = -1.0;
        mvHit = mvSide - mvHalfChord;
        mvClip = mvDepth.xy + mvDepth.zw * mvHit.z;
    }
    if (mvClip.y <= 0.0) discard;
    float mvZ = 0.5 + 0.5 * mvClip.x / mvClip.y;
    if (mvZ < 0.0 || mvZ > 1.0) discard;
    gl_FragDepth = max(gl_FragCoord.z, mvZ);
"""

_SPHERE_NORMAL = """
    vertexVC.xyz = mvSphere.xyz + mvSphere.w * mvHit;
    normalVCVSOutput = mvHit * mvSign;
    // Move the headlight highlight slightly up and left for the inked material.
    normalVCVSOutput.z = dot(normalVCVSOutput, vec3(-0.33, 0.38, 0.864));
"""

_SPHERE_LIGHT = """
    // The screen derivative converts the radial distance into pixels. Limit
    // the stroke to a fraction of the radius so tiny atoms retain their hue.
    float mvWidth = min(0.225 / mvGrad, mvInkWidth);
    float mvInk = 1.0 - smoothstep(mvWidth - 0.65, mvWidth + 0.65, (1.0 - mvR) / mvGrad);
    vec3 mvFill = (0.16 - 0.12 * max(0.0, normalVCVSOutput.z)) * diffuseColor;
    gl_FragData[0].rgb = mix(gl_FragData[0].rgb + mvFill, vec3(0.025, 0.03, 0.04), mvInk);
"""

_TUBE_LIGHT = """
    vec3 mvEye = cameraParallel != 0 ? vec3(0.0, 0.0, 1.0) : normalize(-vertexVC.xyz);
    float mvFacing = dot(normalVCVSOutput, mvEye);
    float mvEdge = mvFacing * mvFacing;
    float mvGrad = max(1e-6, length(vec2(dFdx(mvEdge), dFdy(mvEdge))));
    float mvInk = 1.0 - smoothstep(mvInkWidth - 0.64, mvInkWidth + 0.64, mvEdge / mvGrad);
    gl_FragData[0].rgb = mix(gl_FragData[0].rgb, vec3(0.025, 0.03, 0.04), mvInk);
"""


def _append(replace, section: str, code: str) -> None:
    # Keep the tag so that VTK also performs its normal substitutions.
    tag = "//VTK::" + section
    replace(tag, True, tag + "\n" + code + "\n", False)


def apply_sphere_outline(actor, source, display_mode: str) -> bool:
    """Configure a shared analytic glyph. Its source must stay at 4 x 3."""
    if source is None or display_mode not in {"Ball-and-stick", "CPK", "VDW"}:
        return False
    shader = _shader_property(actor, "vtkOpenGLGlyph3DMapper")
    if shader is None:
        return False
    vertex = shader.AddVertexShaderReplacement
    fragment = shader.AddFragmentShaderReplacement
    _append(vertex, "PositionVC::Dec", "flat out vec4 mvSphere;\nout vec3 mvPoint;\nflat out vec4 mvDepth;")
    _append(vertex, "PositionVC::Impl", _SPHERE_VERTEX)
    _append(fragment, "System::Dec", _CONSERVATIVE_DEPTH)
    _append(fragment, "PositionVC::Dec", "flat in vec4 mvSphere;\nin vec3 mvPoint;\nflat in vec4 mvDepth;")
    _append(fragment, "Depth::Impl", _SPHERE_DEPTH)
    _append(fragment, "Normal::Impl", _SPHERE_NORMAL)
    _append(fragment, "Light::Impl", _SPHERE_LIGHT)
    _set_width(actor, 1.30 if display_mode == "Ball-and-stick" else 1.55)
    source.SetThetaResolution(4)
    source.SetPhiResolution(3)
    actor.molevia_gpu_outline = "sphere"
    sync_outline_material(actor)
    return True


def apply_tube_outline(actor) -> bool:
    """Colour the silhouette of the existing vtkTubeFilter surface in place."""
    shader = _shader_property(actor, "vtkOpenGLPolyDataMapper")
    if shader is None:
        return False
    _append(shader.AddFragmentShaderReplacement, "Light::Impl", _TUBE_LIGHT)
    _set_width(actor, 1.04)
    actor.molevia_gpu_outline = "tube"
    sync_outline_material(actor)
    return True
