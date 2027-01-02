"""Exercise the update UI offline in the real window. No camera, browser or account."""
import os
import sys
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
out = Path(os.environ.get('DRYLESS_QA_OUTPUT', root / 'qa-output')) / 'updates'
out.mkdir(exist_ok=True, parents=True)
sys.path.insert(0, str(root))
profile = tempfile.TemporaryDirectory()
os.environ['DRYLESS_DATA_DIR'] = profile.name
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from PyQt6.QtCore import QPoint, QEvent, QCoreApplication
import config
import ui
from main import GLOBAL_QSS
from update_check import UpdateResult, UpdateChecker
from version import VERSION

app = QApplication([])
app.setStyle('Fusion')
ui.load_bundled_fonts()
app.setStyleSheet(GLOBAL_QSS)
checks = []
def check(name, condition):
    assert condition, name
    checks.append(name)

def metadata(version, extension=None):
    base = 'https://github.com/yuejianli-z/Dryless/releases'
    assets = []
    if extension:
        name = f'Dryless-{version}-Windows-x64.{extension}'
        assets.append(dict(name=name, state='uploaded', size=1234,
                           browser_download_url=f'{base}/download/v{version}/{name}'))
    return json.dumps(dict(tag_name='v' + version, draft=False, prerelease=False,
                           html_url=f'{base}/tag/v{version}', assets=assets)).encode()


def wait_for_check():
    for _ in range(200):
        QTest.qWait(5)
        if not row.checker.busy:
            return
    raise AssertionError('Update check did not complete')


w = ui.DrylessApp(start_worker=False)
w.resize(1100,700)
w.show()
w._on_nav('settings')
w.settings._show_tab(1)
row = w.settings.updates
nav = w.sidebar._buttons['settings']
series, revision = VERSION.split('-')[0].rsplit('.', 1)
v1, v2, v3, v4 = [f'{series}.{int(revision)+i}' for i in range(1, 5)]
url = f'https://github.com/yuejianli-z/Dryless/releases/tag/v{v1}'
available = UpdateResult('available', True, v1, url)
try:
    if row.checker.preview:
        check('No preview polling', not row.checker.check() and not row._auto.isVisible())
    else:
        check('Automatic checks enabled by default', row.checker.enabled and
              row._auto.isVisible() and row._auto.isChecked())
    with patch('update_check._fetch_release', return_value=metadata(v1, 'exe')) as http, patch(
               'widgets.update_row.QDesktopServices.openUrl',return_value=True) as browser:
        row.action.click()
        check('One request', not row.action.isEnabled() and browser.call_count==0)
        wait_for_check()
        check('New release badge', nav._has_update and row.skip.isVisible() and http.call_count==1)
        row.action.click()
        check('Exact URL',browser.call_count==1 and browser.call_args[0][0].toString()==url)
        w._on_nav('monitor')
        w.settings._show_tab(0)
        w._on_nav('settings')
        check('Badge opens general', w.settings._tab_stack.currentIndex()==1)
        for mode in ('dark','light'):
            w._apply_theme(mode)
            for language in ('zh','en'):
                config.LANGUAGE = language
                w._on_language_changed()
                app.processEvents()
                key=mode+'-'+language
                check(key+' action width',row.action.fontMetrics().horizontalAdvance(row.action.text())+12<=row.action.width())
                check(key+' detail width',row.detail.fontMetrics().horizontalAdvance(row.detail.text())<=row.detail.width())
                check(key+' aligned',row.action.mapTo(w,QPoint()).x()+row.action.width()==w.settings._project_link.parentWidget().mapTo(w,QPoint()).x()+w.settings._project_link.parentWidget().width())
                check(key+' image', w.grab().save(str(out/(key+'-update.png'))))
        row.skip.click()
        check('Dismiss badge',not nav._has_update and not row.skip.isVisible() and row.action.isEnabled())
        http.return_value = metadata(v2)
        row.action.click()
        wait_for_check()
        check('No package has no link', not nav._has_update and not row.release and
              not row.skip.isVisible() and row.action.isEnabled())
        for language, expected in [('zh', '暂无适用于 Windows 的安装包。'),
                                   ('en', 'No Windows installer is available yet.')]:
            config.LANGUAGE = language
            w._on_language_changed()
            app.processEvents()
            check(language + ' no package', row.detail.text() == expected)
            check(language + ' no package fits', row.detail.fontMetrics().horizontalAdvance(expected)
                  <= row.detail.width())
        http.return_value = metadata(v2, 'msi')
        row.action.click()
        wait_for_check()
        check('MSI retry restores badge', nav._has_update and row.release.version == v2)
        if not row.checker.preview:
            for version, extension in [(v3, 'exe'), (v4, None)]:
                http.return_value = metadata(version, extension)
                with patch('update_check.time.time', return_value=row.checker._last + 86400):
                    check('Next daily check ' + version, row.checker.check())
                    wait_for_check()
                if extension:
                    check('New notification replaces stale badge', row.release.version == version)
                else:
                    check('No package clears old badge silently', not nav._has_update and
                          row.release is None and row._state == 'idle' and not row.skip.isVisible())
        else:
            row.skip.click()
        row._receive(UpdateResult('current',True))
        check('No upgrade',row._state=='current' and row.release is None)
        row._receive(UpdateResult('error',True))
        check('Offline retry', row._state=='error' and row.action.isEnabled())
        check('User opens link only', browser.call_count == 1)
        # Verify the additional automatic-check switch fits in a stable build.
        row.checker.shutdown()
        row.checker=UpdateChecker(row,version='0.3.0')
        row._auto.setChecked(True)
        row._auto.show()
        row.policy.show()
        row._receive(available)
        app.processEvents()
        check('Stable update fits',row.detail.fontMetrics().horizontalAdvance(row.detail.text())<=row.detail.width())
        row._auto.click()
        check('Opt out',not row.checker.enabled)
finally:
    w.close()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    profile.cleanup()
(out/'report.json').write_text(json.dumps(checks,indent=2),encoding='utf8')
print(len(checks),'offline UI checks passed')
