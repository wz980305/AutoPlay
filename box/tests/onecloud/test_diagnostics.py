import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts/onecloud'))
import diagnostics
import platform_openwrt

STATIONS = """Station 02:00:00:00:00:a1 (on wlx020000000010)
\tinactive time:\t40 ms
\ttx packets:\t12000
\ttx retries:\t3500
\ttx failed:\t12
\tsignal:  \t-61 [-61] dBm
\ttx bitrate:\t292.5 MBit/s
\trx bitrate:\t433.3 MBit/s
Station 02:00:00:00:00:a4 (on wlx020000000010)
\tinactive time:\t0 ms
\tsignal:  \t-40 dBm
"""


class ParseTests(unittest.TestCase):
    def test_stations(self):
        peers = platform_openwrt.parse_stations(STATIONS)
        self.assertEqual(peers[0], {'peer': '00:a1', 'signal': -61, 'rx_mbps': 433.3, 'tx_mbps': 292.5,
                                    'tx_packets': 12000, 'tx_retries': 3500, 'tx_failed': 12, 'inactive_ms': 40})
        self.assertEqual(peers[1]['peer'], '00:a4')
        self.assertIsNone(peers[1]['tx_retries'])

    def test_the_drive_log_keeps_what_the_driver_said_and_who_the_station_is(self):
        # The F50's firmware reports the address alone: eight nulls a station, five stations, every 10 s.
        known = {'02:00:00:00:00:a4': {'ip': '100.96.0.150', 'name': 'iPhone'}}
        peers = platform_openwrt.stations(STATIONS, known)
        self.assertEqual(peers[1], {'peer': '00:a4', 'signal': -40, 'inactive_ms': 0, 'ip': '100.96.0.150', 'name': 'iPhone'})
        self.assertEqual(platform_openwrt.stations('Station 02:00:00:00:00:B7 (on wlan0)\n', {}), [{'peer': '00:B7'}])

    def test_neighbours_come_from_the_arp_table_and_the_leases(self):
        with tempfile.TemporaryDirectory() as tmp:
            arp, leases = Path(tmp) / 'arp', Path(tmp) / 'leases'
            arp.write_text('IP address       HW type     Flags       HW address            Mask     Device\n'
                           '100.96.0.150     0x1         0x2         02:00:00:00:00:A4     *        br-lan\n'
                           '100.96.0.9       0x1         0x0         00:00:00:00:00:00     *        br-lan\n')
            leases.write_text('1790000000 02:00:00:00:00:a4 100.96.0.150 iPhone 01:02\n'
                              '1790000000 02:00:00:00:00:c1 100.96.0.160 * *\n')
            self.assertEqual(platform_openwrt.neighbours(arp, leases),
                             {'02:00:00:00:00:a4': {'ip': '100.96.0.150', 'name': 'iPhone'},
                              '02:00:00:00:00:c1': {'ip': '100.96.0.160'}})
            self.assertEqual(platform_openwrt.neighbours(Path(tmp) / 'no', Path(tmp) / 'no'), {})


class DiagLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / 'diag'

    def test_append_rotates_and_reads_both_files(self):
        log = diagnostics.DiagLog(self.dir, max_bytes=60)
        for n in range(6):
            log.append({'n': n, 'pad': 'x' * 20})
        self.assertTrue((self.dir / 'diag.1.jsonl').exists())
        numbers = [json.loads(line)['n'] for line in log.text().splitlines()]
        self.assertEqual(numbers, sorted(numbers))
        self.assertEqual(numbers[-1], 5)
        self.assertEqual((self.dir / 'diag.jsonl').stat().st_mode & 0o777, 0o600)

    def test_tail_follows_a_rewritten_log_and_keeps_partial_lines(self):
        path = Path(self.tmp.name) / 'receiver.log'
        tail = diagnostics.LogTail(path)
        self.assertEqual(tail.read(), [])
        path.write_text('a\nb\npart')
        self.assertEqual(tail.read(), ['a', 'b'])
        with path.open('a') as out:
            out.write('ial\nc\n')
        self.assertEqual(tail.read(), ['partial', 'c'])
        path.unlink(); path.write_text('new\n')   # the receiver restarted and rewrote its log
        self.assertEqual(tail.read(), ['new'])

    def test_keep_filters_and_caps(self):
        lines = ['noise'] * 5 + [f'123 [viewer] INFO viewer - viewer stats client=1 fps={n}' for n in range(50)]
        kept = diagnostics.keep(lines)
        self.assertEqual(len(kept), diagnostics.MAX_LINES)
        self.assertTrue(kept[-1].endswith('fps=49'))
        self.assertEqual(diagnostics.keep(['boot 31.2s invitation sent', 'DEBUG x']), ['boot 31.2s invitation sent'])

    def test_the_pages_report_is_kept_whole_and_the_boxs_own_decisions_are_kept(self):
        # 2026-11-10: every viewer line ended at "height", before its stalls, lag and revived numbers.
        report = '170382138 [x] INFO viewer - viewer stats client=1 ' + ' '.join(f'k{n}=1' for n in range(150)) + ' revived=2'
        self.assertGreater(len(report), 300)
        self.assertTrue(diagnostics.keep([report])[0].endswith('revived=2'))
        self.assertEqual(len(diagnostics.keep(['1 [x] WARN y - ' + 'z' * 900])[0]), 300)
        for line in ('1 [carplay-supervisor] INFO playport - no viewer for 300 s: CarPlay released until a page opens',
                     '1 [carplay-supervisor] INFO playport - a viewer opened the page: inviting the iPhone again',
                     '1 [carplay-supervisor] INFO playport - wireless session dropped; inviting its iPhone once without waiting',
                     '1 [x] INFO playport - car location switched on datum=auto',
                     '1 [carplay-supervisor] INFO playport - a page waits for CarPlay: inviting the paired iPhones in turn',
                     "1 [carplay-supervisor] INFO playport - CarPlay ended on the box's page",
                     '1 [x] INFO playport - car location: last 60 s new=58 repeated=2 datum=auto(gcj02)'):
            self.assertEqual(diagnostics.keep([line]), [line])

    def test_what_the_iphone_says_about_sound_is_kept(self):
        # 2026-11-15: the owner asked about silence after the Tesla's own Apple Music; the drive record held no line
        # about sound at all, as the receiver's two were not kept (docs/AUDIO.md §六).
        for line in ('1 [airplay-control] INFO playport - CarPlay resource ownership: [resourceID=1,entity=1, resourceID=2,entity=1]',
                     '1 [airplay-control] INFO playport - audio duckAudio level=0.200 ms=500 volume=-14.0 count=3',
                     '1 [airplay-control] INFO playport - audio unduckAudio level=1.000 ms=500 volume=- count=3',
                     # 1.6.10 (2026-11-22: no sound after a call, and no line said when the call ended)
                     '1 [airplay-control] INFO playport - CarPlay app states: call=iPhone speech=none(mode -1) '
                     'navigation=iPhone [appStateID=1,entity=0,speechMode=-1, appStateID=2,entity=1, appStateID=3,entity=1]'):
            self.assertEqual(diagnostics.keep([line]), [line])
        self.assertEqual(diagnostics.keep(['1 [x] DEBUG playport - AirPlay command type=modesChanged params=resources']), [])

    def test_addresses_and_the_hotspots_name_stay_out(self):
        # 2026-12-05: every "wireless bootstrap" line brought the iPhone's and the box's whole Bluetooth addresses and
        # the Wi-Fi's name into the download, which the Wi-Fi records of 1.7.1 already left out (1.7.2).
        line = ('984 [wireless-bootstrap] INFO wireless - wireless bootstrap: iPhone=02:00:00:00:00:11 '
                'hostBt=02:00:00:00:00:22 wifi=My Car Wi-Fi ch=149')
        self.assertEqual(diagnostics.keep([line]), ['984 [wireless-bootstrap] INFO wireless - wireless bootstrap: '
                                                    'iPhone=..00:11 hostBt=..00:22 wifi=- ch=149'])

    def test_the_supervisors_own_stamps_are_kept_from_this_start_on_and_without_the_wifis_name(self):
        """What a start waited for: none of it was in the record, only the receiver's own lines (review 2026-12-22)."""
        lines = ['boot 17.90s supervisor start', 'boot 30.10s Bluetooth powered', 'restarting: Wi-Fi changed',
                 'boot 80.00s supervisor start (process 79.41s, netifd 9.80s)', 'boot 80.40s receiver launched early',
                 'waiting: Wi-Fi My Car is not up yet',
                 'boot 84.10s Wi-Fi up on channel 149', 'AutoPlay services started on My Car (100.96.0.1, channel 149)',
                 'boot 86.25s Bluetooth powered', 'receiver exited with 1; restart in 2 s',
                 'receiver relaunch: live Wi-Fi or certificate', 'bluetooth helper exited (daemon-exit); restart in 5 s']
        self.assertEqual(diagnostics.keep_supervisor(lines), [lines[i] for i in (3, 4, 6, 8, 9, 10, 11)])
        self.assertEqual(diagnostics.keep_supervisor(['receiver answers no HTTP for 30 s: restarting it']),
                         ['receiver answers no HTTP for 30 s: restarting it'], 'a later read has no start in it')
        self.assertEqual(diagnostics.keep_supervisor([]), [])

    def test_a_warning_brings_the_exception_written_under_it(self):
        # 2026-12-01 and 2026-12-05: "TLS handshake failed:" and nothing more; the cause was on the next lines (1.7.2).
        lines = ['23129812 [eventLoopGroupProxy-3-4] WARN io.netty.handler.ssl.ApplicationProtocolNegotiationHandler - '
                 '[id: 0x2ac029ee, L:/192.0.2.1:18443 ! R:/192.0.2.7:49869] TLS handshake failed:',
                 'io.netty.handler.codec.DecoderException: javax.net.ssl.SSLHandshakeException: Received fatal alert: '
                 'certificate_unknown',
                 '\tat io.netty.handler.codec.ByteToMessageDecoder.callDecode(ByteToMessageDecoder.java:500)',
                 '\tat java.base/java.lang.Thread.run(Thread.java:1583)',
                 'Caused by: javax.net.ssl.SSLHandshakeException: Received fatal alert: certificate_unknown',
                 '\tat java.base/sun.security.ssl.Alert.createSSLException(Alert.java:131)',
                 '\t... 17 more',
                 '23129900 [x] INFO viewer - viewer stats client=1 fps=30']
        kept = diagnostics.keep(lines)
        self.assertEqual(len(kept), 2, 'the stack itself stays out')
        self.assertTrue(kept[0].endswith(
            'TLS handshake failed: | io.netty.handler.codec.DecoderException: javax.net.ssl.SSLHandshakeException: '
            'Received fatal alert: certificate_unknown'), kept[0])
        rooted = diagnostics.keep(['8 [x] ERROR y - setup failed', 'java.lang.IllegalStateException: no session',
                                   '\tat a.b(C.java:1)', 'Caused by: java.io.EOFException: stream ended', '\tat d.e(F.java:2)'])
        self.assertEqual(rooted, ['8 [x] ERROR y - setup failed | java.lang.IllegalStateException: no session '
                                  '<- java.io.EOFException: stream ended'])
        self.assertEqual(diagnostics.keep(['5 [x] WARN playport - tunneled iAP2 control failed: iAP2 link ended',
                                           '6 [x] INFO playport - CarPlay session ended peer=1.2.3.4']),
                         ['5 [x] WARN playport - tunneled iAP2 control failed: iAP2 link ended',
                          '6 [x] INFO playport - CarPlay session ended peer=1.2.3.4'], 'no exception, nothing added')
        plain = diagnostics.keep(['7 [x] WARN y - closed', 'java.nio.channels.ClosedChannelException'])
        self.assertEqual(plain, ['7 [x] WARN y - closed | java.nio.channels.ClosedChannelException'])

    def test_a_clock_that_is_set_says_when_and_by_how_much(self):
        # 2026-12-05: a start line 6 h 23 min early, the box having started from its last saved time (1.7.2).
        class Platform:
            def boot_id(self): return 'abcdef0123'
            def diagnostics(self): return {}
        offsets = iter([1000.0, 1000.2, 1000.1, 24008.0])   # at the start, then one per round
        stopped, log = threading.Event(), diagnostics.DiagLog(self.dir)
        program = Path(self.tmp.name) / 'p'; program.mkdir()
        with patch.object(diagnostics, 'clock_offset', lambda: next(offsets, 24008.1)):
            diagnostics.start(stopped, log, Path(self.tmp.name) / 'none.log', Platform(), {'mode': 'openwrt'},
                              interval=0.02, program=program)
            for _ in range(300):
                if len(log.text().splitlines()) >= 7:
                    break
                stopped.wait(0.02)
            stopped.set()
            time.sleep(0.1)   # the loop's last round ends under the same clock
        clocks = [r for r in map(json.loads, log.text().splitlines()) if r.get('event') == 'clock']
        self.assertEqual([c['moved'] for c in clocks], [23008])
        self.assertIn('wall', clocks[0])

    def test_a_download_opens_with_the_release_and_the_clock(self):
        log = diagnostics.DiagLog(Path(self.tmp.name) / 'd')
        log.append({'uptime': 5})
        lines = log.text({'event': 'download', 'version': '1.4.3', 'wall': 1}).splitlines()
        self.assertEqual(json.loads(lines[0]), {'event': 'download', 'version': '1.4.3', 'wall': 1})
        self.assertEqual(json.loads(lines[1]), {'uptime': 5})
        self.assertEqual(log.text(), '{"uptime":5}\n')

    # 1.8.6: the record keeps every start. The samples hold about three hours of driving and the record of 2026-12-28
    # began 14 minutes into its boot, so how that start had gone was not in it.

    def events(self, marks=False):
        return [json.loads(line) for name in ('events.1.jsonl', 'events.jsonl') if (self.dir / name).exists()
                for line in (self.dir / name).read_text().splitlines() if marks or line != diagnostics.ROTATED]

    def test_a_download_reaches_back_past_the_samples(self):
        log = diagnostics.DiagLog(self.dir, max_bytes=400)
        log.append({'event': 'start', 'uptime': 30.0, 'version': '1.8.6'})
        log.story(43.1, ['41000 [main] INFO server - CarPlay is live',
                         '41100 [ws] INFO viewer - viewer stats client=1 sentFrames=9 fps=36'],
                  ['boot 29.30s supervisor start'])
        for n in range(40):   # the samples of a drive push the start out of their two files
            log.append({'uptime': 50.0 + n * 10, 'pad': 'x' * 40})
        log.append({'event': 'wifi', 'change': 'leave', 'uptime': 460.0, 'peer': 'b7:52'})
        log.append({'uptime': 470.0})
        samples = log.text().splitlines()
        self.assertTrue((self.dir / 'diag.1.jsonl').exists())
        self.assertFalse(any('"start"' in line for line in samples), 'the start is no longer among the samples')

        lines = [json.loads(line) for line in log.download({'event': 'download', 'version': '1.8.6'}).splitlines()]
        self.assertEqual(lines[0], {'event': 'download', 'version': '1.8.6', 'earlier': 2})
        self.assertEqual(lines[1], {'event': 'start', 'uptime': 30.0, 'version': '1.8.6'})
        self.assertEqual(lines[2], {'event': 'lines', 'uptime': 43.1, 'supervisor': ['boot 29.30s supervisor start'],
                                    'log': ['41000 [main] INFO server - CarPlay is live']},
                         'the lines that tell of the start, without the page\'s report')
        self.assertEqual(lines[3:], [json.loads(line) for line in samples], 'then the samples as they are')
        self.assertEqual(sum(1 for line in lines if line.get('event') == 'wifi'), 1,
                         'an event that is among the samples is not there twice')
        self.assertEqual(log.text(), ''.join(line + '\n' for line in samples), 'reading changes nothing')
        self.assertEqual((self.dir / 'events.jsonl').stat().st_mode & 0o777, 0o600)
        # The events file keeps everything it was given, with a mark wherever the samples began a new file.
        kept = self.events(marks=True)
        self.assertEqual([e['event'] for e in kept if e['event'] != 'rotated'], ['start', 'lines', 'wifi'])
        marks = [index for index, e in enumerate(kept) if e['event'] == 'rotated']
        self.assertGreaterEqual(len(marks), 2)
        self.assertGreater(next(index for index, e in enumerate(kept) if e['event'] == 'wifi'), marks[-2],
                           'the leave is of the samples\' own time: after the last mark but one')

        # Nothing older than the samples: the download is the header and the samples. That holds after one new file
        # as well (the first file is still there), and for a box that comes from 1.8.5 with samples and no events file.
        fresh = diagnostics.DiagLog(Path(self.tmp.name) / 'fresh', max_bytes=100)
        fresh.append({'event': 'start', 'uptime': 30.0})
        fresh.story(31.0, ['31000 [main] INFO server - CarPlay is live'])
        fresh.append({'uptime': 40.0})
        whole = [{'event': 'download', 'earlier': 0}, {'event': 'start', 'uptime': 30.0}, {'uptime': 40.0}]
        self.assertEqual([json.loads(line) for line in fresh.download({'event': 'download'}).splitlines()], whole)
        for n in range(2):
            fresh.append({'uptime': 50.0 + n, 'pad': 'x' * 60})
        self.assertTrue((Path(self.tmp.name) / 'fresh' / 'diag.1.jsonl').exists())
        lines = [json.loads(line) for line in fresh.download({'event': 'download'}).splitlines()]
        self.assertEqual(lines[:3], whole)
        self.assertEqual(len(lines), 5)
        # No record at all yet.
        self.assertEqual(diagnostics.DiagLog(Path(self.tmp.name) / 'none').download({'event': 'download'}),
                         '{"event":"download","earlier":0}\n')

    def test_what_comes_round_by_the_clock_stays_out_of_the_events_file(self):
        log = diagnostics.DiagLog(self.dir)
        log.append({'uptime': 1.0, 'event': 'tesla_check', 'host': 'connectivity', 'path': '/', 'reply': 204})
        log.append({'event': 'update', 'uptime': 2.0, 'phase': 'done'})
        told = ['9 [ws] INFO viewer - viewer stats client=1 sentFrames=3 ev=16 firstFrameMs=4660',
                '9 [main] INFO server - car location: the iPhone asked for it',
                '9 [main] INFO server - no viewer for 300 s: CarPlay released until a page opens or the iPhone comes back',
                '9 [main] INFO server - an iPhone is back on the box\'s Wi-Fi after 14 min away: inviting it ahead of the page']
        round_the_clock = ['9 [ws] INFO viewer - viewer stats client=1 sentFrames=3 fps=36 touches=1',
                           '9 [a] INFO xcertplay-usb - Receive: video packets=168 frames=172 at60=40 at30=120 at20=8 slower=4',
                           '9 [a] INFO xcertplay-usb - Receive: audio packets=250',
                           '9 [a] INFO x - resource ownership mainAudio=iPhone',
                           '9 [a] INFO x - audio duckAudio', '9 [a] INFO x - audio unduckAudio',
                           '9 [a] INFO x - CarPlay app states phone=0',
                           '9 [a] INFO x - car location: last fix 40 s ago']
        self.assertEqual(diagnostics.keep(told + round_the_clock), told + round_the_clock, 'the samples keep them all')
        log.story(3.0, round_the_clock[:2] + told + round_the_clock[2:])
        self.assertEqual(self.events(), [{'event': 'update', 'uptime': 2.0, 'phase': 'done'},
                                         {'event': 'lines', 'uptime': 3.0, 'log': told}])
        log.story(4.0, round_the_clock)
        self.assertEqual(len(self.events()), 2, 'a sample with nothing but the usual writes no line')
        self.assertEqual(len(log.text().splitlines()), 2, 'and the samples\' files have the two events alone')

    def test_a_flood_cannot_push_the_starts_out(self):
        clock = [0.0]
        log = diagnostics.DiagLog(self.dir, budget=diagnostics.Budget(burst=5, every=30, clock=lambda: clock[0]))
        log.append({'event': 'start', 'uptime': 1.0})
        for n in range(20):
            log.story(10.0 + n, [f'{n} [x] WARN y - failed {n} a', f'{n} [x] WARN y - failed {n} b'],
                      [f'receiver relaunch {n}'])
        log.append({'event': 'wifi', 'change': 'leave', 'uptime': 31.0})
        log.append({'event': 'start', 'uptime': 2.0})
        events = self.events()
        self.assertEqual([e['event'] for e in events], ['start', 'lines', 'lines', 'start'],
                         'five lines, and a start whatever the budget')
        self.assertEqual(events[1], {'event': 'lines', 'uptime': 10.0, 'supervisor': ['receiver relaunch 0'],
                                     'log': ['0 [x] WARN y - failed 0 a', '0 [x] WARN y - failed 0 b']})
        self.assertEqual(events[2], {'event': 'lines', 'uptime': 11.0, 'supervisor': ['receiver relaunch 1'],
                                     'log': ['1 [x] WARN y - failed 1 a'], 'left_out': 1})
        self.assertEqual(sum(1 for line in log.text().splitlines() if '"wifi"' in line), 1,
                         'the samples\' files take every event')
        clock[0] = 61.0   # two more lines by now
        log.story(70.0, ['a', 'b', 'c'], ['d'])
        self.assertEqual(self.events()[-1], {'event': 'lines', 'uptime': 70.0, 'supervisor': ['d'], 'log': ['a'],
                                             'left_out': 18 * 3 + 1 + 2})
        clock[0] = 100_000.0   # a long quiet time fills the budget and no more than that
        self.assertEqual(log.budget.take(1000), 5)

    def test_a_box_with_nobody_connected_writes_one_sample_in_five_minutes(self):
        class Platform:
            ap_interface = None
            def boot_id(self): return 'abcdef0123'
            def diagnostics(self): return {'temp_c': 41.0}
        receiver = Path(self.tmp.name) / 'receiver.log'
        receiver.write_text('')
        program = Path(self.tmp.name) / 'p'; program.mkdir()
        stopped, log, connected = threading.Event(), diagnostics.DiagLog(self.dir), {'n': 0}
        samples = lambda: [r for r in map(json.loads, log.text().splitlines()) if 'event' not in r]

        def rounds(looks, more):
            seen = looks.call_count
            for _ in range(500):
                if looks.call_count >= seen + more:
                    break
                stopped.wait(0.01)
            self.assertGreaterEqual(looks.call_count, seen + more)

        with patch('diagnostics.ping_targets', return_value={'phone': '192.0.2.150'}) as looks, \
                patch('diagnostics.ping_stats', return_value={'avg': 1.0}), \
                patch('diagnostics.tcp_stats', side_effect=lambda address: dict(connected)), \
                patch('diagnostics.StationEvents.look'):
            diagnostics.start(stopped, log, receiver, Platform(), {'mode': 'ap'}, interval=0.02,
                              state=Path(self.tmp.name), program=program, quiet_every=3600)
            rounds(looks, 9)
            quiet = samples()
            self.assertEqual(len(quiet), 1, 'the first look, and then none for an hour')
            self.assertNotIn('skipped', quiet[0])
            connected['n'] = 2   # CarPlay connects: a sample every round again
            rounds(looks, 4)
            busy = samples()
            self.assertGreaterEqual(len(busy), 1 + 3)
            self.assertGreaterEqual(busy[1]['skipped'], 7, 'and the first of them says how many were not written')
            self.assertEqual(busy[1]['tcp'], {'n': 2})
            self.assertNotIn('skipped', busy[2])
            connected['n'] = 0   # and leaves: one sample of the box at rest, then none
            rounds(looks, 2)
            before = len(samples())
            rounds(looks, 8)
            after = samples()
            self.assertLessEqual(len(after) - before, 1)
            self.assertEqual(after[-1]['tcp'], {'n': 0})
            # A line of the receiver is never held back, and what it tells of is in the events file at once.
            with receiver.open('a') as out:
                out.write('52000 [main] INFO server - wireless bootstrap accepted by the iPhone\n'
                          '52010 [a] INFO xcertplay-usb - Receive: video packets=3 frames=3\n')
            rounds(looks, 3)
            stopped.set()
        last = [r for r in samples() if r.get('log')]
        self.assertEqual(len(last), 1)
        self.assertEqual(len(last[0]['log']), 2)
        self.assertGreaterEqual(last[0]['skipped'], 5)
        told = [e for e in self.events() if e['event'] == 'lines']
        self.assertEqual([e['log'] for e in told], [['52000 [main] INFO server - wireless bootstrap accepted by the iPhone']])
        self.assertEqual(told[0]['uptime'], last[0]['uptime'])
        self.assertEqual(self.events()[0]['event'], 'start')

    def test_without_a_look_at_who_is_connected_every_sample_is_written(self):
        # state=None: the box has not looked (no addresses to ask the tables for), so nothing is held back.
        class Platform:
            def boot_id(self): return 'abcdef0123'
            def diagnostics(self): return {}
        stopped, log = threading.Event(), diagnostics.DiagLog(self.dir)
        program = Path(self.tmp.name) / 'p'; program.mkdir()
        diagnostics.start(stopped, log, Path(self.tmp.name) / 'none.log', Platform(), {'mode': 'sta'}, interval=0.02,
                          program=program, quiet_every=3600)
        for _ in range(300):
            if len(log.text().splitlines()) >= 6:
                break
            stopped.wait(0.02)
        stopped.set()
        self.assertGreaterEqual(len(log.text().splitlines()), 6)

    def test_what_the_car_can_reach_is_said_when_it_changes(self):
        class Platform:
            def boot_id(self): return 'abcdef0123'
            def diagnostics(self): return {}
        status = {'mode': 'openwrt', 'tesla_internet': 'online'}
        stopped, log = threading.Event(), diagnostics.DiagLog(self.dir)
        program = Path(self.tmp.name) / 'p'; program.mkdir()
        diagnostics.start(stopped, log, Path(self.tmp.name) / 'none.log', Platform(), status, interval=0.03, program=program)
        for _ in range(200):
            if len(log.text().splitlines()) >= 4:
                break
            stopped.wait(0.02)
        status['tesla_internet'] = 'offline'
        seen = len(log.text().splitlines())
        for _ in range(200):
            if len(log.text().splitlines()) >= seen + 3:
                break
            stopped.wait(0.02)
        stopped.set()
        said = [r['tesla_internet'] for r in map(json.loads, log.text().splitlines()) if 'tesla_internet' in r]
        self.assertEqual(said, ['online', 'offline'])

    def test_loop_writes_records_with_platform_and_log(self):
        class Platform:
            def boot_id(self): return 'abcdef0123'
            def diagnostics(self): return {'usb_resets': 0, 'link': {'signal': -60}}
        receiver = Path(self.tmp.name) / 'receiver.log'
        receiver.write_text('x WARN something\n')
        stopped = threading.Event()
        log = diagnostics.DiagLog(self.dir)
        program = Path(self.tmp.name) / 'program'; program.mkdir()
        (program / 'version.txt').write_text('2026.10.20\n')
        supervisor = Path(self.tmp.name) / 'supervisor.log'
        supervisor.write_text('boot 17.90s supervisor start\nwaiting: Wi-Fi My Car is not up yet\n')
        diagnostics.start(stopped, log, receiver, Platform(), {'mode': 'sta'}, interval=0.05, program=program,
                          supervisor_log=supervisor)
        for _ in range(100):
            if len(log.text().splitlines()) >= 2:
                break
            stopped.wait(0.02)
        stopped.set()
        records = [json.loads(line) for line in log.text().splitlines()]
        self.assertEqual(records[0]['event'], 'start')
        self.assertEqual(records[0]['boot'], 'abcdef01')
        self.assertEqual(records[0]['version'], '2026.10.20', 'which release the box runs opens every start')
        self.assertEqual(records[1]['mode'], 'sta')
        self.assertEqual(records[1]['link'], {'signal': -60})
        self.assertEqual(records[1]['log'], ['x WARN something'])
        self.assertEqual(records[1]['supervisor'], ['boot 17.90s supervisor start'])




class LogMirrorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.run = Path(tmp.name) / 'logs', Path(tmp.name) / 'run'
        self.root.mkdir()
        self.run.mkdir()

    def test_full_logs_survive_restarts_and_truncation(self):
        receiver = self.run / 'receiver.log'
        receiver.write_text('one\ntwo\npartial')
        mirror = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        mirror.directory.mkdir()
        offsets, handles = {}, {}
        mirror.cycle(offsets, handles)
        self.assertEqual((mirror.directory / 'receiver.log').read_text(), 'one\ntwo\n')   # partial line waits
        # A supervisor restart in the same boot resumes from the saved offsets: nothing twice.
        with receiver.open('a') as log:
            log.write('\nthree\n')
        again = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        again.cycle({k: tuple(v) for k, v in again.load().items()}, {})
        self.assertEqual((mirror.directory / 'receiver.log').read_text(), 'one\ntwo\npartial\nthree\n')
        # Each receiver start rewrites its log: start over and say so.
        receiver.unlink()
        receiver.write_text('fresh\n')
        offsets = {k: tuple(v) for k, v in again.load().items()}
        again.cycle(offsets, {})
        self.assertTrue((mirror.directory / 'receiver.log').read_text().endswith('restarted]\nfresh\n'))

    def started(self):
        """A mirror as the supervisor runs it, its minute far away: only what the test asks for is copied."""
        mirror = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        stopped = threading.Event()
        mirror.start(stopped, interval=3600)
        self.addCleanup(lambda: (stopped.set(), mirror.wake.set(), mirror.thread.join(5)))   # its last cycle, then the directory goes
        for _ in range(100):   # its first cycle
            if mirror.state_file.exists():
                break
            time.sleep(0.02)
        return mirror

    def cycle(self, mirror):
        with mirror.lock:
            mirror.cycle(mirror.offsets, mirror.handles)

    def test_a_restarted_child_keeps_what_the_one_before_it_wrote_last(self):
        # Review 2026-11-22: platform.start() emptied RUN/<name>.log up to a minute after its last copy, so the kept
        # logs of a crashed receiver ended before the reason; and a new log longer than the old one was not seen as
        # new, its beginning skipped. renew() (platform.before_start) copies first and starts the log again.
        receiver = self.run / 'receiver.log'
        receiver.write_text('started\nsession active\n')
        mirror = self.started()
        kept = mirror.directory / 'receiver.log'
        self.assertEqual(kept.read_text(), 'started\nsession active\n')
        with receiver.open('a') as log:
            log.write('Exception in thread main: why it ended\nand a last line cut off')
        mirror.renew('receiver')
        self.assertEqual(receiver.read_text(), '', 'the log begins again')
        with receiver.open('w') as log:   # platform.start()
            log.write('started again, and this run has written more than the one before it\nsecond line\n')
        self.cycle(mirror)
        self.assertEqual(kept.read_text(), 'started\nsession active\nException in thread main: why it ended\n'
                         'and a last line cut off\n[log mirror: receiver.log restarted]\n'
                         'started again, and this run has written more than the one before it\nsecond line\n')
        self.assertEqual(json.loads(mirror.state_file.read_text())['receiver.log'][1], receiver.stat().st_size)

    def test_a_first_start_costs_nothing_and_a_broken_card_never_stops_a_child(self):
        mirror = self.started()
        with patch.object(mirror, 'cycle') as cycle:
            mirror.renew('bluetooth')            # no log yet: a child's first start after a boot
            (self.run / 'bluetooth.log').write_text('')
            mirror.renew('bluetooth')            # an empty one
            cycle.assert_not_called()
        self.assertFalse((mirror.directory / 'bluetooth.log').exists())
        (self.run / 'bluetooth.log').write_text('line\n')
        with patch.object(mirror, 'cycle', side_effect=OSError('card gone')), patch('builtins.print') as said:
            mirror.renew('bluetooth')            # must return, whatever the card does
        self.assertIn('not copied before its restart', said.call_args.args[0])
        # Before start() nothing has been copied and nothing is touched.
        idle = diagnostics.LogMirror(self.root, self.run, 'fedcba9876543210')
        idle.renew('bluetooth')
        self.assertEqual((self.run / 'bluetooth.log').read_text(), 'line\n')
        self.assertFalse(idle.directory.exists())

    def test_offsets_are_replaced_whole(self):
        # A power cut while .offsets.json was written in place left a cut-off file, read as no offsets: the next
        # start copied every log of the boot a second time.
        (self.run / 'receiver.log').write_text('one\n')
        mirror = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        mirror.directory.mkdir()
        replaced = []
        real = Path.replace
        with patch.object(Path, 'replace', autospec=True, side_effect=lambda a, b: (replaced.append((a.name, Path(b).name)), real(a, b))[1]):
            mirror.cycle({}, {})
        self.assertEqual(replaced, [('.offsets.json.tmp', '.offsets.json')])
        self.assertEqual(sorted(p.name for p in mirror.directory.iterdir()), ['.offsets.json', 'receiver.log'])

    @patch('diagnostics.subprocess.run')
    def test_only_run_logs_are_kept(self, run):
        (self.run / 'supervisor.log').write_text('boot 12.0s supervisor start\n')
        mirror = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        mirror.directory.mkdir()
        mirror.cycle({}, {})
        run.assert_not_called()   # OpenWrt has no journalctl; nothing is run
        self.assertEqual((mirror.directory / 'supervisor.log').read_text(), 'boot 12.0s supervisor start\n')
        self.assertEqual(sorted(p.name for p in mirror.directory.iterdir()), ['.offsets.json', 'supervisor.log'])

    def test_mirror_is_bounded_minute_wise_and_flushes_on_errors(self):
        # reliability_audit #11: 5 MB per file and boot, a cycle a minute, at once when an error line arrives.
        self.assertEqual(diagnostics.MIRROR_INTERVAL, 60)
        self.assertEqual(diagnostics.LOG_FILE_MAX, 5_000_000)
        (self.run / 'receiver.log').write_text('INFO fine\n')
        mirror = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        mirror.directory.mkdir()
        offsets, handles = {}, {}
        self.assertFalse(mirror.cycle(offsets, handles))
        with (self.run / 'receiver.log').open('a') as log:
            log.write('ERROR something broke\n')
        self.assertTrue(mirror.cycle(offsets, handles), 'an error line asks for an immediate flush')
        self.assertFalse(mirror.wake.is_set())
        mirror.flush_now()
        self.assertTrue(mirror.wake.is_set())
        with patch.object(diagnostics, 'LOG_FILE_MAX', 20):
            (self.run / 'big.log').write_text('x' * 100 + '\n')
            mirror.cycle(offsets, handles)
            text = (mirror.directory / 'big.log').read_text()
            self.assertIn('size limit reached', text)
            self.assertLess(len(text), 100)

    def test_a_long_ram_log_begins_again_once_copied(self):
        # Review 2026-12-04: a RAM log grew for as long as its child ran, long after its copy had stopped.
        receiver = self.run / 'receiver.log'
        mirror = diagnostics.LogMirror(self.root, self.run, 'abcdef0123456789')
        mirror.directory.mkdir()
        offsets, handles = {}, {}
        with patch.object(diagnostics, 'RUN_LOG_MAX', 30):
            with receiver.open('a') as log:
                log.write('line one\nline two\n')
            mirror.cycle(offsets, handles)
            self.assertEqual(receiver.read_text(), 'line one\nline two\n')   # short: left alone
            with receiver.open('a') as log:
                log.write('line three\nline four\npart')
            mirror.cycle(offsets, handles)
            self.assertEqual(receiver.stat().st_size, 0)
            self.assertEqual(offsets['receiver.log'][1], 0)
            with receiver.open('a') as log:   # its child appends (platform.start)
                log.write('line five\n')
            mirror.cycle(offsets, handles)
        copy = (mirror.directory / 'receiver.log').read_text()
        self.assertEqual(copy, 'line one\nline two\nline three\nline four\npart\nline five\n')
        self.assertEqual(receiver.read_text(), 'line five\n')
        self.assertEqual(diagnostics.RUN_LOG_MAX, 2_000_000)

    def test_old_boots_are_pruned(self):
        for index in range(12):
            (self.root / f'boot{index:02d}').mkdir()
            os.utime(self.root / f'boot{index:02d}', (index, index))
        mirror = diagnostics.LogMirror(self.root, self.run, 'current0')
        mirror.directory.mkdir()
        mirror.prune()
        left = sorted(d.name for d in self.root.iterdir())
        self.assertEqual(len(left), diagnostics.LOG_BOOTS)
        self.assertIn('current0', left)
        self.assertNotIn('boot00', left)

    def test_network_counters_parse_snmp(self):
        with patch('diagnostics.Path.read_text', return_value=(
                'Tcp: RtoAlgorithm OutSegs RetransSegs\nTcp: 1 500 7\n'
                'Udp: InDatagrams RcvbufErrors\nUdp: 900 3\n')):
            self.assertEqual(diagnostics.net_counters(),
                             {'tcp_out': 500, 'tcp_retrans': 7, 'udp_in': 900, 'udp_rcvbuf_err': 3})



class StationEventTests(unittest.TestCase):
    """Review 2026-12-04: the samples showed the iPhone gone, not when it went or why."""

    PHONE, CAR = '02:00:00:00:00:a4', '02:00:00:00:00:b7'

    def setUp(self):
        self.records, self.dump, self.syslog = [], '', ''
        self.ok = True
        log = Mock(append=self.records.append)
        self.platform = Mock(ap_interface='wlan0', neighbours=lambda: {
            self.PHONE: {'ip': '100.96.0.150', 'name': 'iPhone'}, self.CAR: {'ip': '100.96.0.151'}})
        self.events = diagnostics.StationEvents(log, self.platform, phone=lambda: '100.96.0.150', run=self.commands)

    def commands(self, argv, **kwargs):
        if argv[0] == 'iw':
            self.assertEqual(argv[1:], ['dev', 'wlan0', 'station', 'dump'])
            return Mock(returncode=0 if self.ok else 1, stdout=self.dump)
        self.assertEqual(argv[0], 'logread')
        return Mock(returncode=0, stdout=self.syslog)

    def stations(self, *macs):
        self.dump = ''.join(f'Station {mac} (on wlan0)\n\tinactive time:\t10 ms\n' for mac in macs)

    def test_joins_and_leaves_are_recorded_as_they_happen(self):
        self.stations(self.CAR)
        self.events.look()
        self.assertEqual(self.records, [], 'the first look only learns who is there')
        self.stations(self.CAR, self.PHONE.upper())
        self.events.look()
        self.assertEqual(len(self.records), 1)
        joined = self.records[0]
        self.assertEqual({k: joined[k] for k in ('event', 'change', 'peer', 'ip', 'name', 'is')},
                         {'event': 'wifi', 'change': 'join', 'peer': '00:a4', 'ip': '100.96.0.150', 'name': 'iPhone',
                          'is': 'phone'})
        self.assertIsInstance(joined['uptime'], float)
        self.assertNotIn('syslog', joined)
        self.events.look()
        self.assertEqual(len(self.records), 1, 'nothing changed')
        self.stations(self.PHONE)
        self.events.look()
        self.assertEqual((self.records[1]['change'], self.records[1]['peer'], self.records[1].get('is')),
                         ('leave', '00:b7', None))
        self.assertNotIn('syslog', self.records[1], 'only the phone has its system log lines kept')

    def test_the_phones_leave_keeps_what_the_system_log_says_about_it(self):
        self.stations(self.PHONE)
        self.events.look()
        noise = [f'Thu Dec  4 10:00:{i:02d} 2026 kern.warn kernel: [sprdwl] rx noise {i}' for i in range(30)]
        about = [f'Thu Dec  4 10:01:{i:02d} 2026 daemon.info hostapd: wlan0: STA 02:00:00:00:00:A4 IEEE 802.11: '
                 f'disassociated (reason {i})' for i in range(14)]
        about.append('Thu Dec  4 10:01:59 2026 kern.info kernel: sta 02-00-00-00-00-a4 deauth by 02:00:00:00:00:10 '
                     + 'x' * 300)
        self.syslog = '\n'.join(noise + about) + '\n'
        self.stations()
        self.events.look()
        left = self.records[-1]
        self.assertEqual((left['change'], left['is']), ('leave', 'phone'))
        self.assertEqual(len(left['syslog']), diagnostics.LEAVE_LINES)
        self.assertIn('STA ..00:a4 IEEE 802.11: disassociated (reason 13)', left['syslog'][-2])
        self.assertTrue(left['syslog'][-1].endswith('x' * 10))
        self.assertIn('sta ..00:a4 deauth by ..00:10', left['syslog'][-1])
        self.assertLessEqual(max(map(len, left['syslog'])), diagnostics.LEAVE_LINE_CHARS)
        self.assertFalse([line for line in left['syslog'] if '02:00:00' in line], 'MAC addresses are cut')

    def test_a_list_that_cannot_be_read_changes_nothing(self):
        self.stations(self.PHONE)
        self.events.look()
        self.ok = False
        self.stations()
        self.events.look()
        self.assertEqual(self.records, [])
        self.ok = True
        self.stations(self.PHONE)
        self.events.look()
        self.assertEqual(self.records, [], 'still there: no leave and no join')
        self.platform.ap_interface = ''
        self.stations()
        self.events.look()
        self.assertEqual(self.records, [])

    def test_short_macs(self):
        self.assertEqual(diagnostics.short_macs('a 02:00:00:00:00:A4 b 02-00-00-00-00-b7 c 12:34'),
                         'a ..00:a4 b ..00:b7 c 12:34')


# /proc/net/tcp as a little-endian box prints it: 10.0.0.2:7000 and others with the phone at 10.0.0.5, a listener,
# another peer and a connection in TIME_WAIT.
TCP_TABLE = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0200000A:1B58 0500000A:C738 01 00000000:00000000 00:00000000 00000000     0        0 31337 1 0000000000000000 20 4 30 10 -1
   1: 0200000A:A1B2 0500000A:C739 01 000005A8:00001000 01:00000014 00000002     0        0 31338 1 0000000000000000 45 4 30 7 5
   2: 0200000A:46A3 0600000A:D000 01 00000010:00000000 00:00000000 00000000     0        0 31339 1 0000000000000000 20 4 30 10 -1
   3: 00000000:1B58 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 31340 1 0000000000000000 100 0 0 10 0
   4: 0200000A:1B58 0500000A:C740 06 00000000:00000000 03:00000F9A 00000000     0        0 0 3 0000000000000000
"""

# /proc/net/tcp6 as the same box prints it (1.8.2): the receiver's Java sockets are IPv6 ones that take IPv4 too, so
# the phone's connections to 10.0.0.2:7000 and 18443 are here, as ::ffff:10.0.0.5, beside a real IPv6 peer.
TCP6_TABLE = """  sl  local_address                         remote_address                        st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0000000000000000FFFF00000200000A:1B58 0000000000000000FFFF00000500000A:C741 01 00000000:00000020 00:00000000 00000000     0        0 41337 1 0000000000000000 20 4 30 10 -1
   1: 0000000000000000FFFF00000200000A:4813 0000000000000000FFFF00000500000A:C742 01 00000800:00000000 01:00000014 00000003     0        0 41338 1 0000000000000000 60 4 30 7 5
   2: 000080FE00000000FF4F5EA00200000A:1B58 000080FE00000000FF4F5EA00500000A:C743 01 00000000:00000000 00:00000000 00000000     0        0 41339 1 0000000000000000 20 4 30 10 -1
   3: 00000000000000000000000000000000:4813 00000000000000000000000000000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 41340 1 0000000000000000 100 0 0 10 0
"""


class LagTests(unittest.TestCase):
    @patch('diagnostics.subprocess.run')
    def test_ping_burst_and_tcp_state(self, run):
        run.return_value = Mock(stdout='5 packets transmitted, 4 received, 20% packet loss, time 410ms\n'
                                       'rtt min/avg/max/mdev = 2.1/48.5/180.0/60.2 ms\n')
        self.assertEqual(diagnostics.ping_stats('10.0.0.5'), {'loss': 20.0, 'min': 2.1, 'avg': 48.5, 'max': 180.0})
        run.return_value = Mock(stdout='ESTAB 0 0 10.0.0.2:7000 10.0.0.5:51000\n'
                                       '\t cubic rtt:85.2/20.1 ato:40 bytes_received:123456 retrans:0/7 rcv_rtt:120.5 lost:2\n')
        self.assertEqual(diagnostics.tcp_stats('10.0.0.5'),
                         [{'local': '7000', 'rtt': 85.2, 'rcv_rtt': 120.5, 'retrans': 7.0, 'rx_bytes': 123456.0, 'lost': 2.0}])
        run.return_value = Mock(stdout='5 packets transmitted, 0 received, 100% packet loss, time 4100ms\n')
        self.assertEqual(diagnostics.ping_stats('10.0.0.5'), {'loss': 100.0})

    def test_a_ping_without_the_short_interval_is_asked_the_plain_way_and_says_why_it_failed(self):
        # 2026-11-10: "phone": null and "tcp": null in all 941 records of a drive.
        calls = []
        def run(argv, **_):
            calls.append(argv)
            if '-i' in argv:
                return Mock(stdout='', stderr='ping: invalid number \'0.1\'\n')
            return Mock(stdout='3 packets transmitted, 3 packets received, 0% packet loss\n'
                               'round-trip min/avg/max = 1.2/3.4/9.9 ms\n', stderr='')
        with patch.object(diagnostics, '_ping_interval', True), patch('diagnostics.subprocess.run', side_effect=run):
            self.assertEqual(diagnostics.ping_stats('10.0.0.5'), {'loss': 0.0, 'min': 1.2, 'avg': 3.4, 'max': 9.9})
            self.assertEqual(diagnostics.ping_stats('10.0.0.5')['avg'], 3.4)
            self.assertEqual(sum('-i' in argv for argv in calls), 1, 'remembered')
        with patch.object(diagnostics, '_ping_interval', False), \
                patch('diagnostics.subprocess.run', return_value=Mock(stdout='', stderr='ping: bad address\nmore')):
            self.assertEqual(diagnostics.ping_stats('10.0.0.5'), {'error': 'ping: bad address'})
        with patch('diagnostics.subprocess.run', side_effect=FileNotFoundError):
            self.assertEqual(diagnostics.tcp_stats('10.0.0.5', table=TCP_TABLE)['n'], 2, 'no ss: the kernel table (1.7.2)')

    def test_the_kernel_table_gives_the_worst_of_the_phones_connections(self):
        # The F50 has no ss: all 1,356 samples of 2026-12-05 said "no ss" (1.7.2).
        self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.5', TCP_TABLE),
                         {'n': 2, 'rx': 4096, 'tx': 1448, 'rto': 450, 'retr': 2})
        self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.9', TCP_TABLE), {'n': 0})
        self.assertIsNone(diagnostics.kernel_tcp_stats('not an address', TCP_TABLE))

    def test_the_receivers_connections_are_in_the_ipv6_table(self):
        # 2026-12-20: 0 connections to the phone and the car in every sample of two drives, both connected throughout.
        self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.5', TCP6_TABLE), {'n': 2, 'rx': 32, 'tx': 2048, 'rto': 600, 'retr': 3},
                         'an IPv4 address in an IPv6 socket; the real IPv6 peer and the listener are not it')
        both = TCP_TABLE + TCP6_TABLE
        self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.5', both)['n'], 4, 'both tables, the second heading passed over')
        self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.9', TCP6_TABLE), {'n': 0})
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'tcp').write_text(TCP_TABLE)
            (Path(tmp) / 'tcp6').write_text(TCP6_TABLE)
            real = Path
            with patch('diagnostics.Path', side_effect=lambda *parts: real(tmp, *parts[1:]) if parts[:1] == ('/proc/net',) else real(*parts)):
                self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.5')['n'], 4, 'read from both files')
                (Path(tmp) / 'tcp').unlink()
                self.assertEqual(diagnostics.kernel_tcp_stats('10.0.0.5')['n'], 2, 'tcp6 alone')
                (Path(tmp) / 'tcp6').unlink()
                self.assertIsNone(diagnostics.kernel_tcp_stats('10.0.0.5'), 'neither')

    @patch('diagnostics.subprocess.run')
    def test_phone_address_on_the_current_network(self, run):
        import ipaddress
        run.return_value = Mock(stdout='default via 192.168.43.1 dev wlx proto dhcp\n')
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / 'receiver').mkdir()
            (state / 'receiver/phone-presence.json').write_text(json.dumps({'phones': {'02:00:00:00:00:E2': {'networks': {
                '192.168.78.0/24': {'ip': '192.168.78.63'}, '192.168.43.0/24': {'ip': '192.168.43.123'}}}}}))
            targets = diagnostics.ping_targets(state, [ipaddress.ip_network('192.168.43.0/24')])
        self.assertEqual(targets, {'gateway': '192.168.43.1', 'phone': '192.168.43.123'})



class CarLinkTests(unittest.TestCase):
    """Where a frozen picture came from (2026-12-15): the car's round trips and connections, the hotspot's counters."""

    def test_the_car_is_the_station_with_a_teslas_name(self):
        peers = [{'peer': '..00:a4', 'ip': '192.0.2.150', 'name': 'iPhone'},
                 {'peer': '..00:a1', 'ip': '192.0.2.160', 'name': 'Tesla_Model_3'}]
        self.assertEqual(diagnostics.car_address(peers), '192.0.2.160')
        self.assertIsNone(diagnostics.car_address(peers[:1]))
        self.assertIsNone(diagnostics.car_address([{'peer': '..00:a1', 'name': 'Tesla_Model_Y'}]), 'no address yet')
        self.assertIsNone(diagnostics.car_address(None))

    def test_the_hotspots_counters(self):
        with tempfile.TemporaryDirectory() as tmp:
            stats = Path(tmp) / 'wlan0' / 'statistics'
            stats.mkdir(parents=True)
            for name, value in (('tx_packets', 1200), ('tx_errors', 3), ('tx_dropped', 7), ('rx_packets', 900)):
                (stats / name).write_text(f'{value}\n')
            self.assertEqual(diagnostics.wifi_counters('wlan0', Path(tmp)), {'tx': 1200, 'tx_err': 3, 'tx_drop': 7, 'rx': 900})
            self.assertEqual(diagnostics.wifi_counters('wlan9', Path(tmp)), {})

    def test_each_sample_pings_the_car_and_reads_its_connections(self):
        class Platform:
            ap_interface = 'wlan0'
            def boot_id(self): return 'abcdef0123'
            def diagnostics(self):
                return {'peers': [{'peer': '..00:a4', 'ip': '192.0.2.150', 'name': 'iPhone'},
                                  {'peer': '..00:a1', 'ip': '192.0.2.160', 'name': 'Tesla_Model_3'}]}
        with tempfile.TemporaryDirectory() as tmp:
            receiver = Path(tmp) / 'receiver.log'
            receiver.write_text('')
            program = Path(tmp) / 'program'; program.mkdir()
            (program / 'version.txt').write_text('2026.12.15\n')
            log = diagnostics.DiagLog(Path(tmp) / 'diag')
            stopped = threading.Event()
            with patch('diagnostics.ping_targets', return_value={'phone': '192.0.2.150'}), \
                    patch('diagnostics.ping_stats', side_effect=lambda address: {'avg': 2.0 if address.endswith('160') else 9.0}), \
                    patch('diagnostics.tcp_stats', side_effect=lambda address: {'n': 1, 'tx': 1448 if address.endswith('160') else 0}), \
                    patch('diagnostics.wifi_counters', return_value={'tx': 1200, 'tx_err': 3}), \
                    patch('diagnostics.StationEvents.look'):
                diagnostics.start(stopped, log, receiver, Platform(), {'mode': 'ap'}, interval=0.05, state=Path(tmp),
                                  program=program)
                for _ in range(100):
                    if len(log.text().splitlines()) >= 2:
                        break
                    stopped.wait(0.02)
                stopped.set()
            sample = [json.loads(line) for line in log.text().splitlines()][1]
            # The same car on the Wi-Fi with no connection to the box (the page closed).
            idle_log, again = diagnostics.DiagLog(Path(tmp) / 'diag-idle'), threading.Event()
            with patch('diagnostics.ping_targets', return_value={'phone': '192.0.2.150'}), \
                    patch('diagnostics.ping_stats', side_effect=lambda address: {'avg': 2.0 if address.endswith('160') else 9.0}), \
                    patch('diagnostics.tcp_stats', side_effect=lambda address: {'n': 0}), \
                    patch('diagnostics.wifi_counters', return_value={}), \
                    patch('diagnostics.StationEvents.look'):
                diagnostics.start(again, idle_log, receiver, Platform(), {'mode': 'ap'}, interval=0.05, state=Path(tmp),
                                  program=program)
                for _ in range(100):
                    if len(idle_log.text().splitlines()) >= 2:
                        break
                    again.wait(0.02)
                again.set()
            idle = [json.loads(line) for line in idle_log.text().splitlines()][1]
        self.assertEqual(sample['ping'], {'phone': {'avg': 9.0}, 'car': {'avg': 2.0}})
        self.assertEqual(sample['tcp_car'], {'n': 1, 'tx': 1448})
        self.assertEqual(idle['ping'], {'phone': {'avg': 9.0}}, 'a car without the page open is not pinged')
        self.assertEqual(idle['tcp_car'], {'n': 0})
        self.assertEqual([peer.get('is') for peer in idle['peers']], ['phone', 'car'])
        self.assertEqual(sample['tcp'], {'n': 1, 'tx': 0})
        self.assertEqual([peer.get('is') for peer in sample['peers']], ['phone', 'car'])
        self.assertEqual(sample['wifi'], {'tx': 1200, 'tx_err': 3})

if __name__ == '__main__':
    unittest.main()
