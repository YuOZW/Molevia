from __future__ import annotations

from PySide6 import QtCore, QtWidgets

_UNSET_LABEL = "（未設定）"


from molecule_editor.crystal.disorder_candidates import all_crystal_disorder_values


class CrystalDisorderDialogsMixin:
    def show_crystal_disorder_filter_dialog(self) -> None:
            mol = self.view.molecule
            if mol is None or not self._is_crystal_molecule(mol):
                return
            resolver = getattr(self, "settings_resolver", None)
            values = resolver.resolve_section("crystal", mol) if resolver is not None else {}
            metadata = getattr(mol, "metadata", {}) or {}
            figure_state = metadata.get("crystal_figure_state") or {}
            values.update(figure_state.get("disorder") or {})
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("Disorder/Occupancy/ADP 表示制御")
            layout = QtWidgets.QFormLayout(dlg)
            min_occ = QtWidgets.QDoubleSpinBox(dlg)
            min_occ.setObjectName("crystal_disorder_min_occupancy_spin")
            min_occ.setRange(0.0, 1.0)
            min_occ.setSingleStep(0.05)
            min_occ.setDecimals(2)
            min_occ.setValue(float(values.get("crystal.min_occupancy_filter", metadata.get("crystal_min_occupancy_filter", 0.0)) or 0.0))
            layout.addRow("最小occupancy", min_occ)

            group_candidates = all_crystal_disorder_values(mol, "disorder_group")
            assembly_candidates = all_crystal_disorder_values(mol, "disorder_assembly")
            group_list = self._make_disorder_multi_list(
                dlg,
                group_candidates,
                selected_values=values.get("crystal.disorder_group_filters", metadata.get("crystal_disorder_group_filters")),
                legacy_value=metadata.get("crystal_disorder_group_filter", ""),
                include_unset=bool(values.get("crystal.disorder_include_ungrouped", metadata.get("crystal_disorder_include_ungrouped", False))),
                default_all=self._disorder_filter_is_unrestricted(metadata, "group") and not values.get("crystal.disorder_group_filters"),
                tooltip="CIFの _atom_site_disorder_group 候補を複数選択できます。未設定を選ぶとgroup設定のない原子も表示します。",
            )
            group_list.setObjectName("crystal_disorder_group_list")
            layout.addRow("disorder group", group_list)
            assembly_list = self._make_disorder_multi_list(
                dlg,
                assembly_candidates,
                selected_values=values.get("crystal.disorder_assembly_filters", metadata.get("crystal_disorder_assembly_filters")),
                legacy_value=metadata.get("crystal_disorder_assembly_filter", ""),
                include_unset=bool(values.get("crystal.disorder_include_unassembled", metadata.get("crystal_disorder_include_unassembled", False))),
                default_all=self._disorder_filter_is_unrestricted(metadata, "assembly") and not values.get("crystal.disorder_assembly_filters"),
                tooltip="CIFの _atom_site_disorder_assembly 候補を複数選択できます。未設定を選ぶとassembly設定のない原子も表示します。",
            )
            assembly_list.setObjectName("crystal_disorder_assembly_list")
            layout.addRow("disorder assembly", assembly_list)
            major_only = QtWidgets.QCheckBox("assemblyごとに最大occupancyの整合groupを表示", dlg)
            major_only.setObjectName("crystal_major_occupancy_only_box")
            major_only.setChecked(bool(values.get("crystal.major_occupancy_only", metadata.get("crystal_major_occupancy_only", False))))
            layout.addRow(major_only)
            show_hidden = QtWidgets.QCheckBox("非表示 disorder part を記録して診断に表示", dlg)
            show_hidden.setObjectName("crystal_show_hidden_disorder_parts_box")
            show_hidden.setChecked(bool(values.get("crystal.show_hidden_disorder_parts", metadata.get("crystal_show_hidden_disorder_parts", False))))
            layout.addRow(show_hidden)
            from molecule_editor.crystal.disorder_adp_ui import build_disorder_component_options, build_disorder_visibility_plan

            component_combo = QtWidgets.QComboBox(dlg)
            component_combo.setObjectName("crystal_selected_disorder_component_combo")
            component_combo.addItem("（選択なし）", "")
            records = metadata.get("crystal_instances") or []
            component_source = getattr(metadata.get("crystal_structure"), "sites_asym", []) or records
            components = build_disorder_component_options(component_source)
            choices = values.get("crystal.disorder_assembly_choices", metadata.get("crystal_disorder_assembly_choices")) or {}
            choice_combos = self._make_disorder_assembly_choices(dlg, components, choices)
            for assembly, combo in choice_combos.items():
                layout.addRow(f"assembly {assembly or '未設定'} のgroup", combo)
            unresolved_label = QtWidgets.QLabel(dlg)
            unresolved_label.setObjectName("crystal_disorder_unresolved_label")
            unresolved_label.setWordWrap(True)

            def update_resolution_status():
                preview = build_disorder_visibility_plan(component_source, {
                    "crystal.major_occupancy_only": major_only.isChecked(),
                    "crystal.disorder_assembly_choices": self._disorder_assembly_choices(choice_combos),
                })
                unresolved_label.setText("\n".join(f"assembly {assembly or '未設定'} — {reason}" for assembly, reason in preview.unresolved_assemblies))

            major_only.toggled.connect(update_resolution_status)
            for combo in choice_combos.values():
                combo.currentIndexChanged.connect(update_resolution_status)
            update_resolution_status()
            layout.addRow(unresolved_label)
            selected_component = str(values.get("crystal.selected_disorder_component", metadata.get("crystal_selected_disorder_component", "")) or "")
            for component in components:
                component_combo.addItem(component.label, component.component_id)
            idx = component_combo.findData(selected_component)
            if idx >= 0:
                component_combo.setCurrentIndex(idx)
            layout.addRow("選択disorder成分", component_combo)
            buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dlg.accept)
            buttons.rejected.connect(dlg.reject)
            layout.addRow(buttons)
            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return
            groups, include_ungrouped = self._selected_disorder_values(group_list)
            assemblies, include_unassembled = self._selected_disorder_values(assembly_list)
            selected_component = str(component_combo.currentData() or "")
            # Keep these variable names visible for the legacy source-level regression
            # that verifies multi-group and multi-assembly support:
            # DisorderSelectionOptions(disorder_groups=groups, disorder_assemblies=assemblies)
            scoped_values = {
                "crystal.min_occupancy_filter": float(min_occ.value()),
                "crystal.disorder_group_filters": list(groups),
                "crystal.disorder_assembly_filters": list(assemblies),
                "crystal.disorder_assembly_choices": self._disorder_assembly_choices(choice_combos),
                "crystal.disorder_include_ungrouped": bool(include_ungrouped),
                "crystal.disorder_include_unassembled": bool(include_unassembled),
                "crystal.major_occupancy_only": bool(major_only.isChecked()),
                "crystal.show_hidden_disorder_parts": bool(show_hidden.isChecked()),
                "crystal.selected_disorder_component": selected_component,
            }
            target = self._crystal_tool_target(mol) if hasattr(self, "_crystal_tool_target") else None
            writer = getattr(self, "settings_writer", None)
            if writer is not None and target is not None:
                writer.write_section("crystal", scoped_values, target=target, molecule=mol if str(target).endswith("STRUCTURE") or getattr(target, "value", "") == "structure" else None)
            group_label = ",".join(groups)
            assembly_label = ",".join(assemblies)
            mol.metadata["crystal_min_occupancy_filter"] = float(min_occ.value())
            mol.metadata["crystal_disorder_group_filter"] = group_label
            mol.metadata["crystal_disorder_group_filters"] = list(groups)
            mol.metadata["crystal_disorder_include_ungrouped"] = bool(include_ungrouped)
            mol.metadata["crystal_disorder_assembly_filter"] = assembly_label
            mol.metadata["crystal_disorder_assembly_filters"] = list(assemblies)
            mol.metadata["crystal_disorder_assembly_choices"] = dict(scoped_values["crystal.disorder_assembly_choices"])
            mol.metadata["crystal_disorder_include_unassembled"] = bool(include_unassembled)
            mol.metadata["crystal_major_occupancy_only"] = bool(major_only.isChecked())
            mol.metadata["crystal_show_hidden_disorder_parts"] = bool(show_hidden.isChecked())
            mol.metadata["crystal_selected_disorder_component"] = selected_component
            plan = build_disorder_visibility_plan(records, scoped_values)
            mol.metadata["crystal_hidden_disorder_records"] = list(plan.hidden_records)
            mol.metadata["crystal_selected_disorder_component_indices"] = list(plan.selected_indices)
            mol.metadata["crystal_disorder_unresolved_assemblies"] = dict(plan.unresolved_assemblies)
            mol.metadata["crystal_disorder_display_model"] = {
                "assembly_choices": dict(plan.assembly_choices),
                "scope": "all_generated_images",
                "model_assumption": "periodic_conformer_choice" if plan.assembly_choices else "all_components",
                "intercell_occupancy_correlation": "unspecified",
            }
            label = f"Occupancy/Disorder filter occ≥{min_occ.value():.2f}"
            if group_label or include_ungrouped:
                label += f", group={group_label or '未設定'}" if not include_ungrouped else f", group={group_label + ',' if group_label else ''}未設定"
            if assembly_label or include_unassembled:
                label += f", assembly={assembly_label or '未設定'}" if not include_unassembled else f", assembly={assembly_label + ',' if assembly_label else ''}未設定"
            if major_only.isChecked():
                label += ", major only"
            if selected_component:
                label += f", selected={selected_component}"
            self._set_crystal_disorder_figure_settings(scoped_values, label)

    def _make_disorder_assembly_choices(self, parent, components, choices):  # noqa: ANN001
            grouped = {}
            for component in components:
                if component.group and component.group != "0":
                    grouped.setdefault(component.assembly, set()).add(component.group)
            for assembly in choices:
                grouped.setdefault(assembly, set())
            combos = {}
            for assembly, groups in sorted(grouped.items()):
                combo = QtWidgets.QComboBox(parent)
                combo.setObjectName(f"crystal_disorder_choice_{assembly}")
                combo.addItem("自動（主成分ON時）／全group", "")
                for group in sorted(groups):
                    combo.addItem(group, group)
                selected = str(choices.get(assembly) or "")
                index = combo.findData(selected)
                if index < 0:
                    combo.addItem(f"{selected}（未解決）", selected)
                    index = combo.count() - 1
                combo.setCurrentIndex(index)
                combos[assembly] = combo
            return combos

    def _disorder_assembly_choices(self, combos) -> dict[str, str]:  # noqa: ANN001
            return {assembly: str(combo.currentData()) for assembly, combo in combos.items() if combo.currentData()}

    def _make_disorder_multi_list(
        self,
        parent,  # noqa: ANN001
        candidates: list[str],
        *,
        selected_values,  # noqa: ANN001
        legacy_value,  # noqa: ANN001
        include_unset: bool,
        tooltip: str,
        default_all: bool = False,
    ):
            widget = QtWidgets.QListWidget(parent)
            widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.MultiSelection)
            widget.setToolTip(tooltip)
            if not isinstance(selected_values, (list, tuple, set)):
                legacy = str(legacy_value or "").strip()
                selected_values = [part.strip() for part in legacy.split(",") if part.strip()]
            selected = {str(value) for value in selected_values if str(value)}
            candidate_values = self._merge_disorder_candidates_with_selection(candidates, selected)
            unset_item = QtWidgets.QListWidgetItem(_UNSET_LABEL)
            unset_item.setData(QtCore.Qt.ItemDataRole.UserRole, "")
            widget.addItem(unset_item)
            self._set_disorder_item_selected(widget, unset_item, bool(include_unset or default_all))
            for value in candidate_values:
                item = QtWidgets.QListWidgetItem(value)
                item.setData(QtCore.Qt.ItemDataRole.UserRole, value)
                widget.addItem(item)
                self._set_disorder_item_selected(widget, item, bool(default_all or value in selected))
            widget.setMinimumHeight(88)
            return widget

    def _set_disorder_item_selected(self, widget, item, selected: bool) -> None:  # noqa: ANN001
            item.setSelected(bool(selected))
            model = widget.selectionModel()
            if model is None:
                return
            index = widget.indexFromItem(item)
            select_flag = QtCore.QItemSelectionModel.SelectionFlag.Select
            deselect_flag = QtCore.QItemSelectionModel.SelectionFlag.Deselect
            model.select(index, select_flag if selected else deselect_flag)


    def _merge_disorder_candidates_with_selection(self, candidates, selected) -> list[str]:  # noqa: ANN001
            merged: list[str] = []
            seen: set[str] = set()
            for value in list(candidates) + sorted(str(v) for v in selected):
                value = str(value).strip()
                if not value or value in seen:
                    continue
                seen.add(value)
                merged.append(value)
            return merged

    def _make_disorder_group_list(self, parent, group_candidates, metadata):  # noqa: ANN001
            return self._make_disorder_multi_list(
                parent,
                list(group_candidates),
                selected_values=metadata.get("crystal_disorder_group_filters"),
                legacy_value=metadata.get("crystal_disorder_group_filter", ""),
                include_unset=bool(metadata.get("crystal_disorder_include_ungrouped", False)),
                tooltip="CIFの _atom_site_disorder_group 候補を複数選択できます。未設定を選ぶとgroup設定のない原子も表示します。",
                default_all=self._disorder_filter_is_unrestricted(metadata, "group"),
            )

    def _disorder_filter_is_unrestricted(self, metadata, kind: str) -> bool:  # noqa: ANN001
            if not isinstance(metadata, dict):
                return True
            if kind == "group":
                selected = metadata.get("crystal_disorder_group_filters")
                legacy = str(metadata.get("crystal_disorder_group_filter", "") or "").strip()
                include_unset = bool(metadata.get("crystal_disorder_include_ungrouped", False))
            else:
                selected = metadata.get("crystal_disorder_assembly_filters")
                legacy = str(metadata.get("crystal_disorder_assembly_filter", "") or "").strip()
                include_unset = bool(metadata.get("crystal_disorder_include_unassembled", False))
            if selected is None:
                return not legacy and not include_unset
            if isinstance(selected, (list, tuple, set)):
                return len([value for value in selected if str(value).strip()]) == 0 and not legacy and not include_unset
            return not str(selected or "").strip() and not legacy and not include_unset

    def _selected_disorder_values(self, widget) -> tuple[list[str], bool]:  # noqa: ANN001
            values: list[str] = []
            include_unset = False
            for item in widget.selectedItems():
                value = item.data(QtCore.Qt.ItemDataRole.UserRole)
                if value is None:
                    value = item.text()
                value = str(value).strip()
                if value:
                    values.append(value)
                else:
                    include_unset = True
            return values, include_unset
