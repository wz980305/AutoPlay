import sys
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts/onecloud'))
from pairing_window import save_json, read_json, attempt_deadline, ATTEMPT_SECONDS, WINDOW_LIMIT_SECONDS, NOTHING_SECONDS
import release
from settings_page import SettingsPage

class PairingTests(unittest.TestCase):
    def setUp(self):
        boot = patch('platform_openwrt.OpenWrtPlatform.boot_id', return_value='synthetic-boot')
        boot.start(); self.addCleanup(boot.stop)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.page=SettingsPage(self.root/'state',lambda:{},lambda _:None,lambda:[])
        self.window=self.page.pairing
        self.asked=[]
    def receiver(self,obeys=True):
        """The receiver's part (CarPlayServer.endAsked): it sees the request, ends CarPlay, and nobody is active."""
        request,presence=self.window.run/release.FILE,self.root/'state/receiver/phone-presence.json'
        def look():
            for _ in range(500):
                if request.exists():
                    self.asked.append(read_json(request))
                    if obeys:
                        save_json(presence,{k:v for k,v in read_json(presence).items() if k!='active'})
                    return
                time.sleep(.01)
        thread=threading.Thread(target=look,daemon=True);thread.start();self.addCleanup(thread.join,5)
    def test_start_rejected_while_someone_is_using_carplay(self):
        save_json(self.root/'state/receiver/phone-presence.json',{'active':'synthetic-A'})
        with patch('pairing_window.subprocess.Popen') as launch:
            with self.assertRaises(ValueError):self.window.start()
            launch.assert_not_called()
    def test_no_start_or_confirmation_without_page_nonce(self):
        with patch.object(self.window,'start') as start:
            with self.assertRaises(ValueError):self.page.apply('/pair',{'action':'start','nonce':'wrong'})
            start.assert_not_called()
    def test_pairing_requires_current_request_and_explicit_confirmation(self):
        self.window.process=Mock();self.window.process.poll.return_value=None
        save_json(self.window.status_file,{'phase':'confirm','request_id':'current','passkey':'123456','name':'Synthetic phone'})
        self.assertFalse(self.window.confirm_file.exists())
        with self.assertRaises(ValueError):self.window.confirm('old',True)
        self.window.confirm('current',False)
        self.assertFalse(read_json(self.window.confirm_file)['accepted'])
        self.window.confirm('current',True)
        self.assertTrue(read_json(self.window.confirm_file)['accepted'])
        self.assertEqual(self.window.confirm_file.stat().st_mode & 0o777,0o600)
    def test_phone_name_is_escaped_on_confirmation_page(self):
        self.window.process=Mock();self.window.process.poll.return_value=None
        save_json(self.window.status_file,{'phase':'confirm','request_id':'current','passkey':'123456','name':'<script>bad</script>'})
        page=self.page.render('')
        self.assertNotIn('<script>bad</script>',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertIn('value=yes',page)

    def test_manual_use_requires_a_paired_phone(self):
        grant=self.root/'state/receiver/pairing-request.json'
        with patch.object(self.window,'devices',return_value={'02:00:00:00:00:02':'Synthetic B'}):
            with self.assertRaises(ValueError):self.window.use('02:00:00:00:00:09')
            self.assertFalse(grant.exists())
            self.window.use('02:00:00:00:00:02')
        self.assertEqual(read_json(grant)['phone'],'02:00:00:00:00:02')
        self.assertEqual(grant.stat().st_mode & 0o777,0o600)
        self.assertFalse((self.window.run/release.FILE).exists(),'nobody was using CarPlay: nothing to end')

    def test_another_iphone_takes_over_from_the_one_in_use(self):
        # Until 1.8.4: 「CarPlay 正在使用中，请先断开再接入此 iPhone」, and nothing that disconnected (review 2026-12-27).
        A,B='02:00:00:00:00:01','02:00:00:00:00:02'
        grant=self.root/'state/receiver/pairing-request.json'
        save_json(self.root/'state/receiver/phone-presence.json',{'active':A})
        with patch.object(self.window,'devices',return_value={A:'A',B:'B'}):
            self.receiver()
            self.assertEqual(self.page.apply('/pair',{'action':'use','phone':B,'nonce':self.window.nonce}),'')
            self.assertEqual(read_json(grant)['phone'],B)
            self.assertGreater(self.asked[0]['until'],time.monotonic()+60,'the grant, and nobody else, as long as it holds')
            self.assertFalse((self.window.run/release.FILE).exists(),'done: B is invited by its grant')
            save_json(self.root/'state/receiver/phone-presence.json',{'active':B})
            grant.unlink()
            self.window.use(B)   # tapped again after it came up: nothing to do
            self.assertFalse(grant.exists())

    def test_a_carplay_that_does_not_end_leaves_everything_as_it_was(self):
        A,B='02:00:00:00:00:01','02:00:00:00:00:02'
        save_json(self.root/'state/receiver/phone-presence.json',{'active':A})
        self.receiver(obeys=False)
        with patch.object(self.window,'devices',return_value={A:'A',B:'B'}),patch.object(release,'ENDING',.3), \
             patch.object(release.end,'__defaults__',(None,.3,time.monotonic,time.sleep)):
            with self.assertRaisesRegex(ValueError,'^暂时无法断开 CarPlay，请稍后再试。$'):self.window.use(B)
        self.assertFalse((self.root/'state/receiver/pairing-request.json').exists())
        self.assertFalse((self.window.run/release.FILE).exists(),'withdrawn: a receiver that looks later ends nothing')

    def test_carplay_can_be_ended_from_the_page(self):
        save_json(self.root/'state/receiver/phone-presence.json',{'active':'02:00:00:00:00:01'})
        self.receiver()
        self.assertEqual(self.page.apply('/pair',{'action':'end','nonce':self.window.nonce}),'')
        self.assertIsNone(self.asked[0]['until'],'until it is asked for')
        self.assertTrue((self.window.run/release.FILE).exists(),'and the request stays: the iPhone is still on the Wi-Fi')

    def test_adding_an_iphone_while_carplay_is_in_use_asks_once(self):
        A='02:00:00:00:00:01'
        save_json(self.root/'state/receiver/phone-presence.json',{'active':A})
        with patch.object(self.window,'devices',return_value={A:'小王的 iPhone'}),patch.object(self.window,'start') as start:
            self.assertEqual(self.page.apply('/pair',{'action':'start','nonce':self.window.nonce}),{'ask':'add'})
            start.assert_not_called()
            page=self.page.render('ask=add').split('<header>',1)[1]
            for part in ('<h1>添加 iPhone</h1>','小王的 iPhone','正在使用','添加时会断开 CarPlay。','value=start>断开并添加','href="/">取消'):
                self.assertIn(part,page)
            self.receiver()
            self.assertEqual(self.page.apply('/pair',{'action':'start','nonce':self.window.nonce,'confirmed':'1'}),'')
            start.assert_called_once()
        self.assertEqual(read_json(self.root/'state/receiver/phone-presence.json'),{})

    def test_nobody_is_invited_while_the_box_looks_round(self):
        ended=threading.Event()
        process=Mock();process.poll.return_value=None;process.wait.side_effect=lambda *a,**k:ended.wait(5)
        with patch('pairing_window.subprocess.Popen',return_value=process):
            self.window.start()
        self.assertGreater(read_json(self.window.run/release.FILE)['until'],time.monotonic()+WINDOW_LIMIT_SECONDS-5)
        ended.set()
        for _ in range(200):
            if not (self.window.run/release.FILE).exists():break
            time.sleep(.01)
        self.assertFalse((self.window.run/release.FILE).exists(),'the window has closed: CarPlay goes on')

    def test_a_search_without_an_iphone_says_what_it_waits_for_and_how_it_ended(self):
        self.window.process=Mock();self.window.process.poll.return_value=None
        stay='请让 iPhone 停留在「设置 → 蓝牙」。'
        for state,said in (({'phase':'waiting','found':[],'waited':5},False),({'phase':'waiting','found':[],'waited':12},True),
                           ({'phase':'waiting','found':[{'address':'02:00:00:00:00:02','name':'B'}],'waited':90},False),
                           ({'phase':'waiting','found':[],'waited':90,'error':'iPhone 未确认配对：再点一次它的名称。'},False)):
            save_json(self.window.status_file,state)
            page=self.page.render('')
            self.assertEqual('尚未找到，'+stay in page,said,state);self.assertEqual(stay in page,said,state)
        # The end: until 1.8.4 the page went back to the list of iPhones without a word.
        self.window.process.poll.return_value=0
        save_json(self.window.status_file,{'phase':'nothing','at':int(time.time())})
        page=self.page.render('')
        for part in ('<h1>添加 iPhone</h1>','没有找到 iPhone',stay,'value=start>重新搜索','value=cancel>取消'):
            self.assertIn(part,page)
        self.assertNotIn('尚未找到',page,'the row says it')
        self.assertNotIn('http-equiv=refresh',page)
        self.page.apply('/pair',{'action':'cancel','nonce':self.window.nonce})
        self.assertIn('<h1>AutoPlay 设置</h1>',self.page.render(''))
        save_json(self.window.status_file,{'phase':'nothing','at':int(time.time())-NOTHING_SECONDS-1})
        self.assertIn('<h1>AutoPlay 设置</h1>',self.page.render(''),'old news')

    def test_an_iphone_that_forgot_the_box_is_offered_to_be_paired_anew(self):
        self.window.process=Mock();self.window.process.poll.return_value=None
        save_json(self.window.status_file,{'phase':'waiting','found':[{'address':'02:00:00:00:00:02','name':'B','added':True},
                                                                      {'address':'02:00:00:00:00:03','name':'C'}]})
        page=self.page.render('')
        self.assertEqual(page.count('<span class=value>重新配对</span>'),1)
        self.assertEqual(page.count('value=pick'),2)

    def test_what_can_be_done_with_each_iphone(self):
        with patch.object(self.window,'devices',return_value={'02:00:00:00:00:01':'A','02:00:00:00:00:02':'<B>'}):
            page=self.page.render('')
            self.assertIn('<b translate=no>&lt;B&gt;</b></span>',page)
            self.assertNotIn('蓝牙 …',page)   # 1.5.0: a row is the name; the address only tells two of one name apart
            self.assertEqual(page.count('value=use'),2)
            save_json(self.root/'state/receiver/phone-presence.json',{'active':'02:00:00:00:00:01','last_phone':'02:00:00:00:00:01'})
            page=self.page.render('')
        # 1.5.0-1.8.4: the iPhone in use was a plain row (nothing could be done to it until it disconnected) and the other
        # one could not be connected meanwhile. Now it can be disconnected and removed, and the other one takes over.
        used,other=page.split('<details>')[1:]
        self.assertIn('<b translate=no>A</b></span><span class=value>正在使用</span>',used)
        self.assertIn('value=end>断开 CarPlay',used)
        self.assertNotIn('value=use',used)
        self.assertIn('value=use>接入 CarPlay',other.split('</details>')[0])
        self.assertNotIn('value=end',other)
        self.assertEqual(page.count('value=remove'),2)
        self.assertNotIn('confirm(',page)   # 1.2.0: the question is a screen of the page (settings_page.confirm_screen)

    def test_a_bluez_too_busy_to_answer_does_not_empty_the_list(self):
        answers=[{'02:00:00:00:00:01':'A'},TimeoutError(),TimeoutError()]
        async def paired(root):
            answer=answers.pop(0)
            if isinstance(answer,Exception):raise answer
            return answer
        with patch('pairing_window.paired_devices',paired),patch('pairing_window.time.monotonic') as clock:
            clock.return_value=1000.0;self.assertEqual(self.window.devices(),{'02:00:00:00:00:01':'A'})
            clock.return_value=1059.0;self.assertEqual(self.window.devices(),{'02:00:00:00:00:01':'A'},'it is calling an iPhone')
            clock.return_value=1061.0;self.assertEqual(self.window.devices(),{},'it is gone')

    def test_two_phones_of_one_name_show_the_end_of_their_addresses(self):
        with patch.object(self.window,'devices',return_value={'02:00:00:00:00:01':'iPhone','02:00:00:00:00:02':'iPhone','02:00:00:00:00:03':'C'}):
            page=self.page.render('')
        self.assertIn('<b translate=no>iPhone</b><span>蓝牙 …00:01</span>',page)
        self.assertIn('<b translate=no>iPhone</b><span>蓝牙 …00:02</span>',page)
        self.assertIn('<b translate=no>C</b></span>',page)

    def test_pick_only_listed_phone_while_idle_and_waiting(self):
        self.window.process=Mock();self.window.process.poll.return_value=None
        save_json(self.window.status_file,{'phase':'waiting','found':[{'address':'02:00:00:00:00:02','name':'B'}]})
        with self.assertRaises(ValueError):self.window.pick('02:00:00:00:00:09')
        save_json(self.root/'state/receiver/phone-presence.json',{'active':'02:00:00:00:00:01'})
        with self.assertRaises(ValueError):self.window.pick('02:00:00:00:00:02')
        self.assertFalse(self.window.pick_file.exists())
        save_json(self.root/'state/receiver/phone-presence.json',{})
        self.page.apply('/pair',{'action':'pick','phone':'02:00:00:00:00:02','nonce':self.window.nonce})
        self.assertEqual(read_json(self.window.pick_file)['address'],'02:00:00:00:00:02')
    def test_waiting_page_lists_found_phones_escaped(self):
        self.window.process=Mock();self.window.process.poll.return_value=None
        save_json(self.window.status_file,{'phase':'waiting','found':[{'address':'02:00:00:00:00:02','name':'<i>B</i>'}],'error':'x'})
        page=self.page.render('')
        self.assertIn('<b translate=no>&lt;i&gt;B&lt;/i&gt;</b></span>',page)
        self.assertIn('value=pick',page)
        self.assertIn('http-equiv=refresh',page)
        self.assertNotIn('<i>B</i>',page)
    def test_only_phone_major_class_is_listed(self):
        from pairing_window import is_phone
        class V:
            def __init__(self,v):self.value=v
        self.assertTrue(is_phone({'Class':V(0x7a020c)}))
        self.assertFalse(is_phone({'Class':V(0x240404)}))
        self.assertFalse(is_phone({}))

    def test_remove_clears_box_side_records(self):
        A,B='02:00:00:00:00:01','02:00:00:00:00:02'
        state=self.root/'state/receiver/phone-presence.json'
        grant=self.root/'state/receiver/pairing-request.json'
        save_json(state,{'active':A,'last_phone':B,'paired':[A,B],'phones':{A:{},B:{'networks':{}}},'declined':{B:{'count':1,'until':9}}})
        save_json(grant,{'phone':B})
        known=state.with_name('phone-presence.known.json');save_json(known,{'last_phone':B,'phones':{A:{},B:{}}})
        removed=[]
        async def fake_remove(root,phone):removed.append(phone)
        with patch.object(self.window,'devices',return_value={A:'A',B:'B'}),patch('pairing_window.remove_device',fake_remove):
            with self.assertRaises(ValueError):self.window.remove('02:00:00:00:00:09')
            # the first press only asks (1.2.0); the confirmed one removes
            self.assertEqual(self.page.apply('/pair',{'action':'remove','phone':B,'nonce':self.window.nonce}),{'ask':'remove','phone':B})
            self.assertEqual(removed,[])
            self.page.apply('/pair',{'action':'remove','phone':B,'nonce':self.window.nonce,'confirmed':'1'})
        self.assertEqual(removed,[B])
        left=read_json(state)
        self.assertEqual(list(left['phones']),[A])
        self.assertEqual(left['active'],A)
        self.assertNotIn('last_phone',left)
        self.assertEqual(left['declined'],{})
        self.assertEqual(left['paired'],[A])
        self.assertFalse(grant.exists())
        self.assertFalse(known.exists(),'its flushed copy gave B back as the last one used (review 2026-12-27)')

    def test_the_iphone_in_use_can_be_removed(self):
        A='02:00:00:00:00:01'
        save_json(self.root/'state/receiver/phone-presence.json',{'active':A,'paired':[A],'phones':{A:{}}})
        removed=[]
        async def fake_remove(root,phone):
            self.assertNotIn('active',read_json(self.root/'state/receiver/phone-presence.json'),'CarPlay ends first')
            removed.append(phone)
        with patch.object(self.window,'devices',return_value={A:'A'}),patch('pairing_window.remove_device',fake_remove):
            self.receiver()
            self.window.remove(A)
        self.assertEqual(removed,[A])
        self.assertFalse((self.window.run/release.FILE).exists())

class AttemptDeadlineTests(unittest.TestCase):
    # 2026-10-19 (F50): a retry late in the 180 s window was cut off while the iPhone was confirming.
    def test_each_attempt_gets_its_own_time_from_when_it_begins(self):
        self.assertEqual(attempt_deadline(180, now=170, opened=0), 170 + ATTEMPT_SECONDS)
        self.assertEqual(attempt_deadline(400, now=10, opened=0), 400)   # never shortened

    def test_the_window_stays_bounded(self):
        self.assertEqual(attempt_deadline(180, now=WINDOW_LIMIT_SECONDS - 5, opened=0), WINDOW_LIMIT_SECONDS)

if __name__=='__main__':unittest.main()


class AgentGenerationGuardTest(unittest.TestCase):
    """The BlueZ agent is a closure over a live bus and cannot run here; the guard against a cancelled attempt's
    late reply confirming the next phone (DashPlay 2026.10.31) is checked in the source instead (sed-proof)."""

    def test_cancel_invalidates_the_attempt_and_late_callbacks_check_the_generation(self):
        import re
        source = (Path(__file__).resolve().parents[2] / "scripts/onecloud/pairing_window.py").read_text()
        cancel = re.search(r"def Cancel\(self\):(.*?)@method\(\)", source, re.S).group(1)
        self.assertIn("attempt_generation += 1", cancel)
        self.assertIn("selected, confirmed = None, False", cancel)
        confirmation = re.search(r"async def RequestConfirmation\(.*?\n        @method\(\)", source, re.S).group(0)
        self.assertIn("generation = attempt_generation", confirmation)
        self.assertIn("generation == attempt_generation", confirmation, "the wait loop stops on Cancel")
        self.assertIn("org.bluez.Error.Canceled", confirmation, "a cancelled attempt never clears the next one's prompt")
        pair = re.search(r"async def pair\(path\):(.*?)\n    agent_path", source, re.S).group(1)
        self.assertEqual(pair.count("if generation != attempt_generation:"), 2)
