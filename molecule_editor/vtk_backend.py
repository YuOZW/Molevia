from __future__ import annotations

"""VTK rendering backend registration helpers.

VTK Python modules register concrete rendering backends through side-effect
imports.  Qt/VTK widgets must have the OpenGL2 backend registered before they
create their render window; otherwise VTK may instantiate the generic
``vtkRenderWindow``/``vtkRenderer`` classes and the 3D view can remain blank.
"""

from functools import lru_cache


@lru_cache(maxsize=1)
def ensure_vtk_rendering_backend_registered() -> None:
    """Register the concrete VTK rendering backend used by the application.

    Keep these imports explicit and local.  They are intentionally imported for
    their side effects and should not be replaced with ``vtkmodules.all``.
    """

    import vtkmodules.vtkRenderingFreeType  # noqa: F401
    import vtkmodules.vtkRenderingOpenGL2  # noqa: F401
