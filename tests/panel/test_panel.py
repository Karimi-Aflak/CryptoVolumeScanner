"""Offline Chromium integration tests. See docs/panel_EN.md for invocation."""
import json, os, unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = dict(schema_version=1, exchange='binance', market='spot', quote_asset='USDT', timeframe='4h', lookback=20, increase_threshold_pct=100, min_average_quote_volume=100000, max_catchup_candles=120, enabled=True)
BOUNDS = {'lookback': (1,500,True), 'increase_threshold_pct':(0,100000,False), 'min_average_quote_volume':(0,1000000000000,False),'max_catchup_candles':(1,500,True)}

class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        exe = os.environ.get('CHROMIUM_PATH')
        cls.browser = cls.pw.chromium.launch(executable_path=exe or None, args=['--no-sandbox'] if os.environ.get('PANEL_NO_SANDBOX')=='1' else [])
    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.pw.stop()
    def setUp(self):
        self.context = self.browser.new_context(accept_downloads=True, offline=True, viewport={'width':1280,'height':900})
        self.page = self.context.new_page(); self.errors=[]; self.network=[]
        self.page.on('pageerror', lambda e:self.errors.append(str(e)))
        self.page.on('request', lambda r:self.network.append(r.url) if r.url.startswith(('http:','https:','ws:','wss:')) else None)
        if os.environ.get('PANEL_TEST_MODE') == 'content':
            self.page.set_content((ROOT/'panel/index.html').read_text(encoding='utf-8'))
        else:
            self.page.goto((ROOT/'panel/index.html').as_uri())
    def tearDown(self):
        self.context.close(); self.assertEqual(self.errors,[]); self.assertEqual(self.network,[])
    def export(self):
        with self.page.expect_download() as info:
            self.page.locator('button[type=submit]').click()
        self.assertEqual(info.value.suggested_filename,'config.json')
        return json.loads(info.value.path().read_text(encoding='utf-8'))
    def import_text(self,text):
        self.page.locator('#file').set_input_files({'name':'test.json','mimeType':'application/json','buffer':text.encode()})
        self.page.wait_for_function("document.getElementById('errors').textContent || document.getElementById('status').textContent")
    def test_defaults(self):
        self.assertEqual(self.export(),DEFAULT)
        if (ROOT/'tests/fixtures/default_config.json').exists():
            self.assertEqual(self.export(),json.loads((ROOT/'tests/fixtures/default_config.json').read_text()))
    def test_round_trip(self):
        cfg=dict(DEFAULT,timeframe='1w',lookback=500,increase_threshold_pct=210.25,min_average_quote_volume=0.25,max_catchup_candles=1,enabled=False)
        self.import_text(json.dumps(cfg)); self.assertIn('معتبر',self.page.locator('#status').inner_text()); self.assertEqual(self.export(),cfg)
    def test_validation_bounds_and_types(self):
        for k,(lo,hi,integer) in BOUNDS.items():
            for v,valid in [(lo,True),(hi,True),(lo-1,False),(hi+1,False),('1',False),(True,False),(None,False),(0.5,not integer and lo<=0.5<=hi)]:
                with self.subTest(key=k,value=v):
                    actual=self.page.evaluate('([k,v])=>validate({...DEFAULT,[k]:v}).length===0',[k,v]); self.assertEqual(actual,valid)
            self.assertFalse(self.page.evaluate('k=>validate({...DEFAULT,[k]:NaN}).length===0',k))
            self.assertFalse(self.page.evaluate('k=>validate({...DEFAULT,[k]:Infinity}).length===0',k))
        for k,v in [('schema_version','1'),('schema_version',2),('exchange','other'),('market','futures'),('quote_asset','USD'),('timeframe','5m'),('enabled',1),('enabled','false'),('enabled',None)]:
            with self.subTest(key=k,value=v): self.assertTrue(self.page.evaluate('([k,v])=>validate({...DEFAULT,[k]:v}).length>0',[k,v]))
        for f in ['1h','4h','8h','12h','1d','1w']:
            self.assertTrue(self.page.evaluate('f=>validate({...DEFAULT,timeframe:f}).length===0',f))
        for k in DEFAULT: self.assertTrue(self.page.evaluate('k=>{const c={...DEFAULT};delete c[k];return validate(c).length>0}',k))
        for raw in ['null','[]','1','true','"x"','{','{"x":NaN}','{"x":Infinity}',json.dumps(dict(DEFAULT,extra=1)),json.dumps(dict(DEFAULT,lookback=1e300))]:
            self.assertTrue(self.page.evaluate('s=>parseConfig(s).errors.length>0',raw))
    def test_rejects_duplicate_keys_like_runtime(self):
        raw = json.dumps(DEFAULT)
        for key in ('enabled', r'enabl\u0065d'):
            with self.subTest(key=key):
                duplicate = raw[:-1] + ', "' + key + '": false}'
                self.assertTrue(self.page.evaluate('s=>parseConfig(s).errors.length>0',duplicate))
        integral = raw.replace('"lookback": 20', '"lookback": 20.0')
        self.assertEqual(self.page.evaluate('s=>parseConfig(s).config.lookback',integral),20)
    def test_invalid_import_and_injection(self):
        self.import_text(json.dumps(dict(DEFAULT,**{'<img src=x onerror=alert(1)>':1})))
        text=self.page.locator('#errors').inner_text(); self.assertIn('Unknown key',text); self.assertIn('کلید ناشناخته',text); self.assertEqual(self.page.locator('#errors img').count(),0)
        self.assertEqual(self.export(),DEFAULT)
    def test_invalid_form(self):
        for key,value in [('lookback',''),('lookback','1.5'),('increase_threshold_pct','100001'),('min_average_quote_volume','-1'),('max_catchup_candles','501')]:
            self.page.locator('#'+key).fill(value); self.page.locator('button[type=submit]').click()
            self.assertEqual(self.page.locator('#'+key).get_attribute('aria-invalid'),'true')
            self.assertTrue(self.page.locator('#errors').inner_text()); self.page.locator('#'+key).fill(str(DEFAULT[key]))
    def test_language_theme_and_preview(self):
        p=self.page; self.assertEqual(p.locator('html').get_attribute('dir'),'rtl'); p.locator('#language').click(); self.assertEqual(p.locator('html').get_attribute('lang'),'en'); self.assertEqual(p.locator('html').get_attribute('dir'),'ltr'); self.assertEqual(p.locator('h1').inner_text(),'Volume scanner settings')
        p.locator('#increase_threshold_pct').fill('210'); self.assertEqual(p.locator('#ratio').inner_text(),'3.1×'); self.assertEqual(p.locator('#exampleIncrease').inner_text(),'+210% = 3.1×'); p.locator('#theme').click(); p.locator('#theme').click(); self.assertEqual(p.locator('html').get_attribute('data-theme'),'dark'); p.locator('#language').click(); self.assertEqual(p.locator('html').get_attribute('dir'),'rtl'); self.assertEqual(p.locator('#ratio').inner_text(),'3.1×')
    def test_schedule(self):
        for n,cron in [('2','12 0,12 * * *'),('3','12 0,8,16 * * *'),('6','12 0,4,8,12,16,20 * * *')]:
            self.page.locator('#schedule').select_option(n); self.assertEqual(self.page.locator('#snippet').input_value(),f"  schedule:\n    - cron: '{cron}'\n"); self.assertNotIn('schedule',self.export())
        self.page.locator('#language').click(); self.assertIn('not instant',self.page.locator('[data-i=delay]').inner_text()); self.assertIn('oldest first',self.page.locator('[data-i=catchup]').inner_text()); self.page.locator('#selectSnippet').click(); self.assertTrue(self.page.evaluate("snippet.selectionEnd > snippet.selectionStart"))
    def test_reset_confirmation(self):
        p=self.page;p.locator('#lookback').fill('40');p.locator('#schedule').select_option('6');p.locator('#reset').click();p.locator('#cancelReset').click();self.assertEqual(p.locator('#lookback').input_value(),'40');p.locator('#reset').click();p.locator('#confirmReset').click();self.assertEqual(p.locator('#schedule').input_value(),'3');self.assertEqual(self.export(),DEFAULT)
    def test_mobile_and_keyboard(self):
        p=self.page
        for width in [320,375,768,1280]:
            p.set_viewport_size({'width':width,'height':850})
            for _ in range(2):
                self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                p.locator('#language').click()
        p.locator('#language').focus(); p.keyboard.press('Tab'); self.assertEqual(p.evaluate('document.activeElement.id'),'theme'); p.keyboard.press('Tab'); self.assertEqual(p.evaluate('document.activeElement.id'),'timeframe')
        for k in ['timeframe',*BOUNDS,'enabled','schedule','snippet']:
            self.assertEqual(p.locator(f'label[for={k}]').count(),1)

if __name__=='__main__': unittest.main(verbosity=2)
