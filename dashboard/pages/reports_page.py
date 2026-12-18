"""Engineering Reports page: compose and export PDF / CSV / Excel reports."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from config.settings import APP_FULL_NAME, OUTPUT_DIR
from dashboard.theme import PALETTE
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    ProvenanceTag,
    StatusChip,
    form_label,
    make_button,
)
from reports.report_generator import (
    PROVENANCE_LEGEND,
    SECTION_ORDER,
    SECTION_TITLES,
    build_report,
    export_all,
    export_report_csv,
    export_report_excel,
    export_report_pdf,
)

SECTION_DESCRIPTIONS = {
    "overview": "Mission overview, provenance legend, active dataset, twin and simulation summary.",
    "dataset": "Active dataset identity, validated metadata, channel statistics and validation findings.",
    "twin": "Engine Digital Twin: controls, cycle results, health index, comparison with healthy baseline and virtual sensors.",
    "simulation": "Engine Simulation: state, latest snapshot and recorded time-history statistics (SIMULATED).",
    "ai": "AI Predictive Maintenance: RUL model metrics from training, fleet predictions and applicability status.",
    "sensors": "Sensor Monitoring: virtual sensor readings and measured dataset channel statistics.",
    "diagnosis": "Fault Diagnosis: headline, observed deviations, candidate signature matches and notes.",
}


class ReportsPage(BasePage):
    def __init__(self, state, parent=None):
        super().__init__(
            "Engineering Reports",
            "Build a structured engineering report from the current session and export it as PDF, CSV (long format) or Excel. Every table carries a provenance label: MEASURED, CALCULATED, AI-PREDICTED, SIMULATED or NOT AVAILABLE.",
            parent,
        )
        self.state = state
        self.last_document = None
        self.last_files: dict[str, Path] = {}
        self.last_directory: Path | None = None

        self.report_chip = StatusChip("NOT GENERATED")
        self.add_header_widget(self.report_chip)

        # ---- report setup ----------------------------------------------------
        setup_row = QHBoxLayout()
        setup_row.setSpacing(12)

        self.meta_card = Card("Report details", "The author and notes are stored in your user settings and reused next time.")
        meta_grid = QGridLayout()
        meta_grid.setHorizontalSpacing(10)
        meta_grid.setVerticalSpacing(8)
        self.title_edit = QLineEdit("AERO-TWIN AI Engineering Report")
        self.author_edit = QLineEdit(str(state.settings.get("author", "AERO-TWIN AI")))
        self.notes_edit = QPlainTextEdit(str(state.settings.get("notes", "")))
        self.notes_edit.setPlaceholderText("Optional notes / session context to include on the cover page of the report.")
        self.notes_edit.setMaximumHeight(78)
        self.include_plots_check = QCheckBox("Include matplotlib figures (twin trend, simulation history, RUL comparison, diagnosis)")
        self.include_plots_check.setChecked(bool(state.settings.get("include_plots", True)))
        meta_grid.addWidget(form_label("Report title"), 0, 0)
        meta_grid.addWidget(self.title_edit, 0, 1)
        meta_grid.addWidget(form_label("Author / organisation"), 1, 0)
        meta_grid.addWidget(self.author_edit, 1, 1)
        meta_grid.addWidget(form_label("Notes"), 2, 0)
        meta_grid.addWidget(self.notes_edit, 2, 1)
        meta_grid.addWidget(self.include_plots_check, 3, 0, 1, 2)
        meta_grid.setColumnStretch(1, 1)
        self.meta_card.add_layout(meta_grid)
        setup_row.addWidget(self.meta_card, 3)

        self.sections_card = Card("Report sections", "Select the sections to include. 'Full report' selects all seven.")
        sec_grid = QGridLayout()
        sec_grid.setHorizontalSpacing(16)
        sec_grid.setVerticalSpacing(6)
        self.section_checks: dict[str, QCheckBox] = {}
        for idx, key in enumerate(SECTION_ORDER):
            check = QCheckBox(f"{SECTION_TITLES[key]}")
            check.setChecked(True)
            check.setToolTip(SECTION_DESCRIPTIONS.get(key, ""))
            self.section_checks[key] = check
            sec_grid.addWidget(check, idx // 2, idx % 2)
        self.sections_card.add_layout(sec_grid)
        self.sections_note = QLabel("")
        self.sections_note.setObjectName("muted")
        self.sections_note.setWordWrap(True)
        self.sections_card.add(self.sections_note)
        sec_btns = QHBoxLayout()
        sec_btns.setSpacing(8)
        sec_btns.addWidget(make_button("Select all", "secondary", slot=lambda: self._set_sections(True)))
        sec_btns.addWidget(make_button("Clear", "ghost", slot=lambda: self._set_sections(False)))
        sec_btns.addStretch(1)
        self.sections_card.add_layout(sec_btns)
        setup_row.addWidget(self.sections_card, 2)
        self.add_layout(setup_row)

        # ---- export actions --------------------------------------------------
        self.export_card = Card(
            "Generate & export",
            f"Files are written to a timestamped folder under {OUTPUT_DIR}. PDF = presentation copy, Excel = one sheet per table, CSV = long format (section, table, provenance, row, column, value).",
        )
        action_grid = QGridLayout()
        action_grid.setHorizontalSpacing(8)
        action_grid.setVerticalSpacing(8)
        self.pdf_btn = make_button("Export PDF", "primary", slot=lambda: self.export_report("pdf"))
        self.csv_btn = make_button("Export CSV", "secondary", slot=lambda: self.export_report("csv"))
        self.excel_btn = make_button("Export Excel", "secondary", slot=lambda: self.export_report("xlsx"))
        self.all_btn = make_button("Generate full report (PDF + CSV + Excel)", "blue", slot=lambda: self.export_report("all"))
        self.open_folder_btn = make_button("Open output folder", "ghost", slot=self.open_output_folder)
        action_grid.addWidget(self.all_btn, 0, 0, 1, 2)
        action_grid.addWidget(self.pdf_btn, 0, 2)
        action_grid.addWidget(self.csv_btn, 0, 3)
        action_grid.addWidget(self.excel_btn, 0, 4)
        action_grid.addWidget(self.open_folder_btn, 0, 5)
        self.export_card.add_layout(action_grid)
        self.status_label = QLabel("No report generated in this session yet.")
        self.status_label.setWordWrap(True)
        self.export_card.add(self.status_label)
        self.add(self.export_card)

        # ---- generated files -------------------------------------------------
        self.files_card = Card("Generated files")
        self.files_table = DataTable(min_height=120, max_height=220)
        self.files_card.add(self.files_table)
        self.files_table.set_data([], columns=[("format", "Format"), ("path", "File"), ("size", "Size"), ("modified", "Written at")])
        self.add(self.files_card)

        # ---- provenance legend + preview summary -----------------------------
        legend_row = QHBoxLayout()
        legend_row.setSpacing(12)
        self.preview_card = Card("Report content summary")
        self.preview_card.set_subtitle("Summary of the most recently generated report document (sections, tables, figures and notes).")
        self.preview_table = DataTable(min_height=220, max_height=360)
        self.preview_card.add(self.preview_table)
        self.preview_text = QLabel("Generate a report to see its content summary.")
        self.preview_text.setObjectName("muted")
        self.preview_text.setWordWrap(True)
        self.preview_card.add(self.preview_text)
        legend_row.addWidget(self.preview_card, 3)

        self.legend_card = Card("Provenance legend", "Labels used in the report and throughout the application.")
        self.legend_table = DataTable(min_height=220, max_height=360)
        self.legend_table.set_data(
            [{"tag": tag, "meaning": meaning} for tag, meaning in PROVENANCE_LEGEND],
            columns=[("tag", "Tag"), ("meaning", "Meaning")],
            stretch_columns=["meaning"],
        )
        self.legend_card.add(self.legend_table)
        legend_row.addWidget(self.legend_card, 2)
        self.add_layout(legend_row)

        # ---- signals ---------------------------------------------------------
        self.state.dataset_changed.connect(self._refresh_summary_label)
        self.state.settings_changed.connect(self._sync_from_settings)
        for check in self.section_checks.values():
            check.toggled.connect(self._update_sections_note)
        self._update_sections_note()
        self._refresh_summary_label()

    # ------------------------------------------------------------------ helpers
    def _set_sections(self, checked: bool) -> None:
        for check in self.section_checks.values():
            check.setChecked(checked)

    def selected_sections(self) -> list[str] | None:
        chosen = [key for key in SECTION_ORDER if self.section_checks[key].isChecked()]
        if not chosen:
            return None
        if len(chosen) == len(SECTION_ORDER):
            return None
        return chosen

    def _update_sections_note(self) -> None:
        chosen = [key for key in SECTION_ORDER if self.section_checks[key].isChecked()]
        missing = [key for key in SECTION_ORDER if key not in chosen]
        text = f"{len(chosen)} of {len(SECTION_ORDER)} sections selected."
        if missing:
            text += " Excluded: " + ", ".join(SECTION_TITLES[k] for k in missing) + "."
        if not chosen:
            text += " Select at least one section to export."
        self.sections_note.setText(text)
        enabled = bool(chosen)
        for button in (self.pdf_btn, self.csv_btn, self.excel_btn, self.all_btn):
            button.setEnabled(enabled)

    def _refresh_summary_label(self) -> None:
        ds = self.state.dataset
        status = self.state.rul_status()
        sim_state = self.state.sim.state
        parts = [
            f"Active dataset: {ds.name if ds is not None else 'none'}",
            f"RUL model: {'available — ' + str(status.get('subset_id')) if status.get('available') else 'NOT AVAILABLE'}",
            f"Simulation: {sim_state.upper()}",
            f"Diagnosis: {'available (' + self.state.last_diagnosis_source + ')' if self.state.last_diagnosis is not None else 'not run'}",
        ]
        self.sections_card.setToolTip("  ·  ".join(parts))

    def _sync_from_settings(self) -> None:
        if not self.author_edit.hasFocus():
            self.author_edit.setText(str(self.state.settings.get("author", "AERO-TWIN AI")))
        self.include_plots_check.setChecked(bool(self.state.settings.get("include_plots", True)))

    def _default_directory(self) -> Path:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        return OUTPUT_DIR / f"report_{stamp}"

    # ------------------------------------------------------------------ export
    def export_report(self, kind: str = "all", directory: str | Path | None = None) -> dict[str, Path]:
        """Build the report document and export the requested format(s)."""
        chosen = self.selected_sections()
        if chosen is None and not any(c.isChecked() for c in self.section_checks.values()):
            self.status_label.setStyleSheet(f"color: {PALETTE['red']}; font-weight: 600;")
            self.status_label.setText("Select at least one report section before exporting.")
            return {}
        author = self.author_edit.text().strip() or "AERO-TWIN AI"
        notes = self.notes_edit.toPlainText().strip()
        include_plots = self.include_plots_check.isChecked()
        self.state.update_settings(author=author, notes=notes, include_plots=include_plots)
        self.status_label.setStyleSheet(f"color: {PALETTE['text']};")
        self.status_label.setText("Building report from the current session…")
        self.report_chip.set_status("BUILDING")
        self.export_card.repaint()
        title = self.title_edit.text().strip() or "AERO-TWIN AI Engineering Report"
        started = time.perf_counter()
        try:
            inputs = self.state.build_report_inputs(author=author, notes=notes, include_plots=include_plots)
            doc = build_report(inputs, sections=chosen, title=title)
            self.last_document = doc
            out_dir = Path(directory) if directory is not None else self._default_directory()
            out_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            stem = f"aero_twin_report_{stamp}"
            kind = kind.lower()
            files: dict[str, Path] = {}
            if kind == "all":
                files = export_all(doc, out_dir, stem=stem)
            elif kind == "pdf":
                files["pdf"] = export_report_pdf(doc, out_dir / f"{stem}.pdf")
            elif kind == "csv":
                files["csv"] = export_report_csv(doc, out_dir / f"{stem}.csv")
            elif kind in ("xlsx", "excel"):
                files["xlsx"] = export_report_excel(doc, out_dir / f"{stem}.xlsx")
            else:
                raise ValueError(f"unknown export format '{kind}'")
        except Exception as exc:  # noqa: BLE001
            self.report_chip.set_status("FAILED")
            self.status_label.setStyleSheet(f"color: {PALETTE['red']}; font-weight: 600;")
            self.status_label.setText(f"Report export failed: {type(exc).__name__}: {exc}")
            self.state.notify(f"Report export failed: {exc}")
            return {}
        elapsed = time.perf_counter() - started
        self.last_files = files
        self.last_directory = out_dir
        self.report_chip.set_status("GENERATED")
        self.status_label.setStyleSheet(f"color: {PALETTE['green']}; font-weight: 600;")
        self.status_label.setText(
            f"Report generated in {elapsed:.1f} s: {len(doc.sections)} section(s), {doc.n_tables} table(s) → "
            + ", ".join(f"{fmt.upper()} {path.name}" for fmt, path in files.items())
            + f". Output folder: {out_dir}"
        )
        self._show_files(files)
        self._show_preview(doc, inputs)
        self.state.notify(f"Report exported ({', '.join(f.upper() for f in files)}): {out_dir}")
        return files

    def _show_files(self, files: dict[str, Path]) -> None:
        rows = []
        for fmt, path in files.items():
            try:
                stat = path.stat()
                size = stat.st_size
                modified = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime))
            except OSError:
                size = None
                modified = "n/a"
            rows.append({"format": fmt.upper(), "path": str(path), "size": size, "modified": modified})
        self.files_table.set_data(
            rows,
            columns=[("format", "Format"), ("path", "File"), ("size", "Size [bytes]"), ("modified", "Written at")],
            formatters={"size": lambda v: f"{v:,}" if isinstance(v, int) else "n/a"},
            stretch_columns=["path"],
        )

    def _show_preview(self, doc, inputs) -> None:
        rows = []
        for section in doc.sections:
            rows.append(
                {
                    "section": section.heading,
                    "provenance": section.provenance,
                    "paragraphs": len(section.paragraphs),
                    "tables": len(section.tables),
                    "table_rows": sum(len(t.rows) for t in section.tables),
                    "figures": len(section.images),
                }
            )
        self.preview_table.set_data(
            rows,
            columns=[
                ("section", "Section"), ("provenance", "Provenance"), ("paragraphs", "Paragraphs"),
                ("tables", "Tables"), ("table_rows", "Table rows"), ("figures", "Figures"),
            ],
            stretch_columns=["provenance"],
        )
        has_figure = any(section.images for section in doc.sections)
        self.preview_text.setText(
            f"{doc.title} — generated {doc.generated_at} by {doc.author}. "
            f"{len(doc.sections)} section(s), {doc.n_tables} table(s), figures: {'included' if has_figure else 'none'}"
            + ("" if inputs.include_plots else " (plots disabled in report settings)") + ". "
            "Provenance: MEASURED values come from the NASA C-MAPSS archive or uploaded files; CALCULATED from the thermodynamic model; "
            "AI-PREDICTED only from NASA-validated models; SIMULATED from the digital twin / simulation worker; missing data is marked NOT AVAILABLE."
        )

    def open_output_folder(self) -> None:
        target = self.last_directory if self.last_directory is not None else OUTPUT_DIR
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def on_show(self) -> None:
        self._refresh_summary_label()
