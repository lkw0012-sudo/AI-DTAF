"""Offline release qualification with synthetic data and actual Qt widgets."""
import json,sys,traceback
from pathlib import Path

def run(app,window,target):
    from PySide6.QtTest import QTest
    from PySide6.QtGui import QIcon
    from PySide6.QtCore import Qt
    from openpyxl import Workbook
    from dtafai.config import DATA_DIR
    from dtafai.core.demo import synthetic_project
    from dtafai.core.project import Project,save_project,load_project
    from dtafai.core.services import StageService,inspect_dema,materialize
    from dtafai.llm.client import get_installed_ollama_models
    from .settings import SettingsDialog
    from .evidence import ChecklistDialog,DEMAViewer
    from .preview import ReportPreview
    from .theme import theme_manager
    target = Path(target).resolve(); target.mkdir(parents=True,exist_ok=True)
    report = {"frozen":bool(getattr(sys,'frozen',False)),"executable":sys.executable,"cwd":str(Path.cwd()),"checks":{}}
    checks = report['checks']; exit_code = 0
    def idle():
        for _ in range(300):
            QTest.qWait(20)
            if not window.controller.busy: return
        raise AssertionError('Worker did not finish')
    try:
        theme_manager().set_mode('light')
        checks['qt_platform'] = app.platformName()
        assert not QIcon(str(DATA_DIR/'DTAFAI.ico')).isNull()
        checks['icon_and_resources'] = True
        window.new(); assert window.controller.project.outputs['inputs'].revision == 0
        checks['new_assessment'] = True
        p = synthetic_project(); p.demo = False
        window.controller.replace(p)
        window.path = target/'synthetic.dtaf.json'; assert window.save()
        window.controller.project = Project(); window.open_path(window.path); idle()
        assert window.controller.project.problem == p.problem
        p = window.controller.project
        checks['save_open'] = True
        window.canvas.select('dtc'); window.inspector.steps.setCurrentIndex(1)
        assert window.selected == 'requirements' and len(window.canvas.nodes) == 8
        window.canvas.fit(); QTest.qWait(100)
        assert window.grab().save(str(target/'framework.png'))
        checks['framework_and_dtc_inspector'] = True
        window.dark_mode_action.trigger(); QTest.qWait(80)
        assert theme_manager().mode == 'dark'
        assert theme_manager().settings.value('appearance/theme') == 'dark'
        assert window.canvas.backgroundBrush().color().name() == '#141c28'
        assert window.grab().save(str(target/'framework-dark.png'))
        appearance = SettingsDialog(window.controller, window); appearance.show(); QTest.qWait(30)
        assert appearance.appearance.currentData() == 'dark'
        appearance.grab().save(str(target/'settings-dark.png')); appearance.reject()
        window.dark_mode_action.trigger()
        assert theme_manager().mode == 'light'
        checks['dark_mode_toggle_and_settings'] = True
        row = next(rect for key,rect in window.canvas.nodes['dtc'].dtc_rows() if key == 'capabilities')
        point = window.canvas.mapFromScene(window.canvas.nodes['dtc'].mapToScene(row.center()))
        QTest.mouseClick(window.canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)
        assert window.selected == 'capabilities'
        window.go_to_next()
        assert window.selected == 'analysis', 'Next step must require review of the synthetic analysis'
        window.canvas.select('simulation')
        assert window.selected == 'fours'
        checks['pathway_navigation'] = True
        settings = SettingsDialog(window.controller,window); settings.show()
        settings.endpoint.setText('http://127.0.0.1:1/v1'); settings.discover(); idle()
        assert 'unavailable' in settings.info.toPlainText().lower()
        checks['missing_ollama_handled'] = True
        settings.close()
        try:
            models = get_installed_ollama_models('http://127.0.0.1:11434/v1',timeout=3)
            checks['available_ollama'] = {'models':models}
        except Exception:
            checks['available_ollama'] = 'Not available; skipped discovery success case'
        check = ChecklistDialog(window.controller,window); check.show(); QTest.qWait(30); check.close()
        checks['checklist'] = True
        book = Workbook(); sheet = book.active; sheet.title = 'Synthetic'
        sheet.append(['Instance ID','Data Element','Functional Activity','Linked To Instance ID','Manual Handling','Data Vessel'])
        sheet.append(['LAB-001','Measured flow','Read flow sensor','','No','Sensor feed'])
        book.save(target/'synthetic.xlsx'); book.close()
        snapshot = inspect_dema(target/'synthetic.xlsx')
        assert snapshot['valid'] and len(snapshot['dataset']['records']) == 1
        viewer = DEMAViewer(snapshot,window); viewer.show(); QTest.qWait(30); viewer.close()
        checks['dema_xlsx_import'] = True
        service = StageService(window.work_root/'release-smoke')
        p.approve('analysis')
        for key in ('cpt','feasibility'):
            p.publish(key,service.execute(p,key),'Synthetic deterministic check'); p.approve(key)
        # Report compilation fixture only: do not claim an AI assessment was run.
        result_data = {
            'fourr':{'recommended_target_level':'R1','recommended_target_name':'Representation','level_evaluations':{'R1':{'summary':'Synthetic laboratory scope','supporting_capabilities':['DS.ST'],'gate_scores':[]}},'planning_summary':'Synthetic report test'},
            'fours':{'simulation_required':'No','recommended_4s_level':'S1','recommended_4s_name':'Modeling','reason':'Synthetic report test','interpretation_table':[{'level_id':'S1','level_name':'Modeling','needed':'No'}]},
            'dtv':{'section2_dtv_role_for_this_use_case':'Synthetic verification plan','dtv_development_and_vv_table':[{'existing_4r_action_item':'Check measured flow','what_should_be_verified':'Sensor calibration'}]},
        }
        for key,result in result_data.items():
            name = {'fourr':'4r','fours':'4s','dtv':'dtv'}[key]
            payload = {'text':'Synthetic report fixture','result':result,'validation_status':'synthetic_fixture','files':{f'{key}/{name}_assessment_result.json':json.dumps(result),f'{key}/{name}_assessment_summary.md':'Synthetic report fixture'}}
            p.publish(key,payload,'Synthetic fixture'); p.approve(key)
        p.set_constraints({'technical_blockers':'Confirm sensor calibration before use.'})
        p.publish('guide',service.execute(p,'guide'),'Deterministic report compilation')
        export = materialize(p,target/'report')
        html = export/'dtaf_digital_twin_build_guide.html'
        assert html.exists() and (export/'artifact_traceability.json').exists()
        checks['guide_compilation_and_export'] = True
        preview = ReportPreview(html,'NEEDS_REVIEW',lambda:None,window)
        loaded = []; preview.view.loadFinished.connect(loaded.append); preview.show()
        for _ in range(300):
            QTest.qWait(30)
            if loaded: break
        assert loaded and loaded[-1], 'Qt WebEngine report failed to load'
        preview.grab().save(str(target/'report-preview.png')); preview.close()
        checks['qt_webengine_preview'] = True
        theme_manager().set_mode('dark')
        preview = ReportPreview(html,'NEEDS_REVIEW',lambda:None,window)
        loaded = []; preview.view.loadFinished.connect(loaded.append); preview.show()
        for _ in range(300):
            QTest.qWait(30)
            if loaded: break
        assert loaded and loaded[-1], 'Dark report preview failed to load'
        from PySide6.QtWebEngineCore import QWebEngineSettings
        assert preview.view.settings().testAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode)
        QTest.qWait(100)
        preview.grab().save(str(target/'report-preview-dark.png')); preview.close()
        theme_manager().set_mode('light')
        checks['dark_report_preview'] = True
        window.canvas.select('guide'); window.render(); QTest.qWait(40)
        assert 'No simulation work' in window.canvas.nodes['fours'].lines[0]
        assert any(e['route'] == 'no' and e['line'].pen().color().name() == '#23836f' for e in window.canvas.edges)
        checks['reviewed_simulation_route'] = True
        window.grab().save(str(target/'completed-framework.png'))
        checks['success'] = True
    except Exception:
        report['error'] = traceback.format_exc(); checks['success'] = False; exit_code = 1
    finally:
        window.controller.dirty = False; window.close()
        checks['window_closed'] = not window.isVisible()
        (target/'smoke-result.json').write_text(json.dumps(report,indent=2),encoding='utf8')
        app.exit(exit_code)
