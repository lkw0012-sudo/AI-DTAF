"""Right-hand framework inspector. Emits intents, never runs engineering code."""
import json
from html import escape
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabWidget, QComboBox, QScrollArea
from .theme import ThemedTextBrowser as QTextBrowser
from dtafai.core.graph import STAGES
from dtafai.core.project import Status
from dtafai.core.frameworks import FRAMEWORKS, STAGE_FRAMEWORK, DTC_LABELS
from .tables import RecordTable


class Inspector(QWidget):
    action = Signal(str)
    stage_selected = Signal(str)
    evidence_selected = Signal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(330)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(16, 12, 12, 12)
        self.group = QLabel("FRAMEWORK INSPECTOR")
        self.group.setObjectName("subtitle")
        self.layout.addWidget(self.group)
        self.title = QLabel()
        self.title.setObjectName("title")
        self.title.setWordWrap(True)
        self.layout.addWidget(self.title)
        self.steps = QComboBox()
        self.steps.currentIndexChanged.connect(lambda index: self.stage_selected.emit(self.steps.itemData(index)) if index >= 0 and self.steps.itemData(index) else None)
        self.layout.addWidget(self.steps)
        self.purpose = QLabel()
        self.purpose.setWordWrap(True)
        self.layout.addWidget(self.purpose)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.layout.addWidget(self.state)
        self.dependencies = QLabel()
        self.dependencies.setWordWrap(True)
        self.dependencies.setObjectName("subtitle")
        self.layout.addWidget(self.dependencies)
        self.reason = QLabel()
        self.reason.setWordWrap(True)
        self.reason.setObjectName("warning")
        self.layout.addWidget(self.reason)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.layout.addWidget(self.tabs, 1)
        self.buttons = {}
        for names in [("run", "edit", "approve"), ("refresh", "open", "evidence"), ("constraints", "export")]:
            row = QHBoxLayout()
            for name in names:
                button = QPushButton(name.title())
                button.clicked.connect(lambda checked=False, n=name: self.action.emit(n))
                row.addWidget(button)
                self.buttons[name] = button
            self.layout.addLayout(row)
        self.buttons["run"].setObjectName("primary")
        self.policy = QLabel("Generated engineering drafts require human review. Review warnings, edit if needed, then Approve. Stale outputs cannot feed execution.")
        self.policy.setObjectName("subtitle")
        self.policy.setWordWrap(True)
        self.layout.addWidget(self.policy)
        self.signature = None

    def show_project(self, project, key, busy=False):
        self.steps.blockSignals(True)
        self.steps.clear()
        dtc = STAGE_FRAMEWORK[key] == "dtc"
        if dtc:
            for s in FRAMEWORKS["dtc"].stages:
                self.steps.addItem(DTC_LABELS[s] + " · " + project.status(s).value.replace('_',' '),s)
            self.steps.setCurrentIndex(self.steps.findData(key))
        self.steps.setVisible(dtc)
        self.steps.blockSignals(False)
        stage, output = STAGES[key], project.outputs[key]
        status = project.status(key)
        framework = FRAMEWORKS["simulation" if key == "fours" else STAGE_FRAMEWORK[key]]
        self.group.setText("STEP " + framework.number + " · " + ("YOUR INPUT & REVIEW" if key in {"inputs","suitability","requirements","capabilities","analysis","cpt","feasibility"} else "ANALYSIS & REVIEW"))
        self.title.setText(framework.title)
        self.purpose.setText("Assess whether simulation is needed. Yes or Partial includes a 4S plan; No proceeds to DTV with the decision recorded. Review and approve either result." if key == "fours" else stage.purpose)
        self.state.setText(status.value.replace("_", " ") + (f" · Revision {output.revision}" if output.revision else ""))
        self.dependencies.setText("Depends on: " + (", ".join(STAGES[k].title for k in stage.dependencies) or "Sector and problem statement"))
        self.reason.setText(output.error or "\n".join(output.stale_reasons[-2:]))
        self.reason.setVisible(bool(self.reason.text()))
        signature = (project.id, key, output.revision, output.reviewed, output.approved, output.error, project.feasibility_method, len(project.audit), json.dumps(project.checklist,sort_keys=True),len(project.dema.get("dataset", {}).get("records", [])))
        if signature != self.signature:
            self.signature = signature
            while self.tabs.count():
                old = self.tabs.widget(0)
                self.tabs.removeTab(0)
                old.deleteLater()
            overview = QTextBrowser()
            overview.setOpenLinks(False)
            overview.anchorClicked.connect(lambda url: self.stage_selected.emit(url.toString().removeprefix("stage:")))
            issues = project.prerequisites(key)
            overview.setHtml('<h3>'+escape(stage.title)+'</h3><p>'+escape(stage.purpose)+'</p><p>Selected AI: '+escape(project.provider.mode+' / '+project.provider.model)+'</p><p>Last execution: '+escape(output.updated or 'Not run')+'</p><h4>Prerequisites</h4>'+(''.join('<p><a href="stage:'+i['stage']+'">'+escape(i['message'])+'</a></p>' for i in issues) or '<p>Required inputs are current.</p>')+'<h4>Review checkpoint</h4>'+''.join('<p>'+escape(w)+'</p>' for w in output.metadata.get('review_warnings',[])))
            self.tabs.addTab(overview,"Overview")
            decisions = QTextBrowser()
            decisions.setPlainText(json.dumps({"sector":project.sector,"problem_statement":project.problem,"implementation_constraints":project.constraints, **({"method":project.feasibility_method,"checklist_answers":project.checklist,"dema_source":project.dema.get('path',''),"dema_issues":project.dema.get('dataset',{}).get('issues',[])} if key == 'feasibility' else {})},indent=2,ensure_ascii=False))
            self.tabs.addTab(decisions,"Inputs / Decisions")
            outputs = QTabWidget()
            self.tabs.addTab(outputs,"Outputs")
            if key == "inputs":
                text = project.problem or "Start with a sector and a clear problem statement. Describe the asset/process, decisions, intended outcomes and available evidence.\n\nChoose Edit to enter your assessment inputs."
            elif output.revision:
                text = output.payload.get("text", "")
            else:
                text = "No output yet. Complete the dependencies, then run this stage."
                if key == "feasibility":
                    text = "Selected method: " + project.feasibility_method.title() + ".\n\nChoose Evidence to select a method, complete the checklist or import and inspect a DEMA workbook."
            viewer = QTextBrowser()
            viewer.setOpenExternalLinks(False)
            viewer.setMarkdown(text)
            outputs.addTab(viewer, "Narrative")
            for field in ("requirements","mappings"):
                if field in output.payload: outputs.addTab(RecordTable(output.payload[field]),field.title())
            if key == "capabilities" and output.revision:
                from dtafai.models.capabilities import CAP_NAME
                rows = [{"id": cid, "capability": CAP_NAME.get(cid, cid), "priority": value} for cid, value in output.payload.get("priorities", {}).items()]
                outputs.addTab(RecordTable(rows), "Selections")
            if key == "analysis":
                for part, content in output.payload.get("parts", {}).items():
                    view = QTextBrowser()
                    view.setMarkdown(content)
                    outputs.addTab(view, part.replace("3_part", "Part "))
            if "result" in output.payload:
                result = output.payload["result"]
                if key == "feasibility":
                    outputs.addTab(RecordTable(result.get("results", []), ["capability_id", "capability_name", "status", "readiness_score", "rationale"]), "Evidence")
                details = QTextBrowser()
                details.setPlainText(json.dumps(result, indent=2, ensure_ascii=False))
                outputs.addTab(details, "Data")
            trace = QTextBrowser()
            trace.setOpenLinks(False)
            trace.anchorClicked.connect(lambda url: self.stage_selected.emit(url.toString().removeprefix("stage:")))
            derived = ''.join('<li><a href="stage:'+a+'">'+escape(STAGES[a].title)+'</a> · revision '+str(rev)+'</li>' for a,rev in output.upstream_revisions.items())
            used = ''.join('<li><a href="stage:'+a+'">'+escape(STAGES[a].title)+'</a> · '+project.status(a).value+'</li>' for a,o in project.outputs.items() if key in o.upstream_revisions)
            records = output.metadata.get('trace_records',[])
            owners = {r['id']:s for s,o in project.outputs.items() for r in o.metadata.get('trace_records',[])}
            detail = ''
            for r in records:
                links = ', '.join('<a href="stage:'+owners[s]+'">'+escape(s)+'</a>' if s in owners else escape(s) for s in r.get('source_ids',[]))
                evidence = r.get('evidence',[])
                from urllib.parse import quote
                evidence_links = ''.join('<p><a href="evidence:'+quote(ref,safe='')+'">'+escape(ref)+'</a></p>' for ref in evidence if isinstance(ref,str)) if key == 'feasibility' else ''
                detail += '<h4>'+escape(r['id'])+'</h4><p>Derived from: '+(links or 'See artifact sources above')+'</p><p>'+escape(r.get('rationale',''))+'</p>'+evidence_links+'<pre>'+escape(json.dumps(r.get('details',[]),indent=2,ensure_ascii=False))+'</pre>'
            trace.anchorClicked.disconnect()
            def navigate(url):
                from urllib.parse import unquote
                value = url.toString()
                if value.startswith('evidence:'): self.evidence_selected.emit(unquote(value[9:]))
                elif value.startswith('stage:'): self.stage_selected.emit(value[6:])
            trace.anchorClicked.connect(navigate)
            trace.setHtml('<h3>Derived from</h3><ul>'+derived+'</ul><h3>Used by</h3><ul>'+used+'</ul><h3>Record links and evidence</h3>'+detail)
            self.tabs.addTab(trace,"Traceability")
            meta = QTextBrowser()
            meta.setPlainText("Origin: " + ("AI generated" if output.ai_generated else "User / deterministic") +
                "\nGeneration: " + output.generation_method + f"\nUser reviewed: {output.reviewed}\nUser edited: {output.user_edited}\nUser approved: {output.approved}" +
                f"\nCreated: {output.created}\nUpdated: {output.updated}\n\nUpstream revisions:\n" + json.dumps(output.upstream_revisions, indent=2) +
                "\n\nArtifact ID: " + output.artifact_id + "\nProvenance / validation:\n" + json.dumps(output.metadata,indent=2,ensure_ascii=False) +
                "\n\nAudit events:\n" + json.dumps([e for e in project.audit if e.get('stage') == key or e.get('event') == 'constraints_edited'],indent=2,ensure_ascii=False))
            self.tabs.addTab(meta, "History")
            if output.history:
                history = QWidget()
                hl = QVBoxLayout(history)
                choice = QComboBox()
                preview = QTextBrowser()
                for version in output.history:
                    choice.addItem(f"Revision {version['revision']} · {version['generation_method']}")
                choice.currentIndexChanged.connect(lambda index, versions=output.history: preview.setMarkdown(versions[index]["payload"].get("text", "")))
                hl.addWidget(choice)
                hl.addWidget(preview)
                preview.setMarkdown(output.history[0]["payload"].get("text", ""))
                self.tabs.addTab(history, "Versions")
        self.buttons["run"].setText("Retry" if status == Status.ERROR else "Generate" if key == "guide" else "Run")
        if key == "fours" and status != Status.ERROR:
            self.buttons["run"].setText("Assess simulation")
        self.buttons["edit"].setText("Enter inputs" if key == "inputs" else "Edit")
        self.buttons["open"].setText("Preview")
        self.buttons["run"].setEnabled(not busy and key != "inputs" and project.can_run(key) and not project.prerequisites(key) and not project.demo)
        self.buttons["edit"].setEnabled(not busy and (key == "inputs" or bool(output.revision) and key in {"suitability", "requirements", "capabilities", "analysis", "fourr", "fours", "dtv"}))
        self.buttons["approve"].setEnabled(not busy and status == Status.NEEDS_REVIEW)
        self.buttons["refresh"].setEnabled(not busy and not project.demo and bool(project.refresh_plan(key)))
        self.buttons["open"].setEnabled(not busy and bool(output.revision) and key in {"guide", "cpt"})
        self.buttons["evidence"].setVisible(key == "feasibility")
        self.buttons["evidence"].setEnabled(not busy)
        self.buttons["open"].setText("Preview")
        self.buttons["constraints"].setText("Constraints")
        self.buttons["constraints"].setVisible(key in {"inputs","guide"})
        self.buttons["constraints"].setEnabled(not busy)
        self.buttons["export"].setVisible(key == "guide")
        self.buttons["export"].setEnabled(not busy and bool(output.revision) and status not in {Status.STALE,Status.ERROR})

