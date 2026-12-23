"""Ciclo real dos processos filhos e exclusão entre inferências, sem modelos."""
import io
import multiprocessing
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from whisper_box.config import BoxError, Settings, effective_config
from whisper_box.jobs import worker_health
from whisper_box.resources import inference_slot
from whisper_box.store import Store
from whisper_box.worker import run_transcription
from support import install_fake_model


def fixture_transcription(connection, settings, job, threads, revision):
    (settings.state / 'child.pid').write_text(str(os.getpid()))
    if job['mode'] == 'crash':
        partial = settings.outputs / '.partial' / job['id'] / '1'
        partial.mkdir(parents=True)
        (partial / 'fragment.txt').write_text('saída parcial sintética')
        os._exit(7)
    if job['mode'] == 'error':
        connection.send(('error', ('invalid_media', 'Mídia inválida.', 1)))
        connection.close()
        return
    if job['mode'] == 'wait':
        def interrupted(_sig, _frame):
            (settings.state / 'child.stopped').write_text('stopped')
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, interrupted)
        connection.send(('progress', 1))
        while True:
            time.sleep(.1)
    connection.send(('progress', 12.5))
    connection.send(('result', {'threads': threads, 'revision': revision}))
    connection.close()


def slot_probe(connection, settings, wait=False):
    connection.send('waiting')
    with inference_slot(settings):
        connection.send('entered')
        if wait:
            time.sleep(30)
    connection.close()


class ResourcesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.settings = Settings(root / 'state', root / 'input', root / 'output', root / 'models')
        self.settings.initialize()

    def execute(self, mode, report=lambda _: None):
        with redirect_stderr(io.StringIO()):
            return run_transcription(self.settings, {'id': 'a' * 32, 'mode': mode}, report,
                                     3, 'fixture-revision', target=fixture_transcription)

    def assert_child_gone(self):
        pid = int((self.settings.state / 'child.pid').read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_transcription_reports_progress_and_releases_process_before_returning(self):
        seen = []
        self.assertEqual(self.execute('success', seen.append), {'threads': 3, 'revision': 'fixture-revision'})
        self.assertEqual(seen, [12.5])
        self.assert_child_gone()

    def test_child_error_and_native_crash_never_leave_a_process_running(self):
        published = self.settings.outputs / ('b' * 32)
        published.mkdir()
        (published / 'keep.txt').write_text('saída concluída sintética')
        for mode, code in [('error', 'invalid_media'), ('crash', 'transcription_failed')]:
            with self.assertRaises(BoxError) as error:
                self.execute(mode)
            self.assertEqual(error.exception.code, code)
            self.assert_child_gone()
        self.assertEqual(list((self.settings.outputs / '.partial').iterdir()), [])
        self.assertEqual((published / 'keep.txt').read_text(), 'saída concluída sintética')

    def test_supervisor_interruption_stops_child_and_allows_cleanup(self):
        def interrupted(_seconds):
            raise SystemExit(0)
        with self.assertRaises(SystemExit):
            self.execute('wait', interrupted)
        self.assert_child_gone()
        self.assertTrue((self.settings.state / 'child.stopped').exists())

    def probe(self, wait=False):
        context = multiprocessing.get_context('spawn')
        receive, send = context.Pipe(duplex=False)
        process = context.Process(target=slot_probe, args=(send, self.settings, wait))
        process.start()
        send.close()
        def cleanup():
            if process.is_alive():
                process.terminate()
            process.join(5)
            receive.close()
            process.close()
        self.addCleanup(cleanup)
        self.assertTrue(receive.poll(5))
        self.assertEqual(receive.recv(), 'waiting')
        return process, receive

    def test_inference_slot_is_shared_across_processes(self):
        with inference_slot(self.settings):
            process, receive = self.probe()
            self.assertFalse(receive.poll(.2))
            self.assertTrue(process.is_alive())
        self.assertTrue(receive.poll(5))
        self.assertEqual(receive.recv(), 'entered')
        process.join(5)
        self.assertEqual(process.exitcode, 0)

    def test_inference_slot_is_released_when_owner_is_killed(self):
        process, receive = self.probe(wait=True)
        self.assertTrue(receive.poll(5))
        self.assertEqual(receive.recv(), 'entered')
        process.kill()
        process.join(5)
        next_process, next_receive = self.probe()
        self.assertTrue(next_receive.poll(5))
        self.assertEqual(next_receive.recv(), 'entered')
        next_process.join(5)
        self.assertEqual(next_process.exitcode, 0)

    def test_waiting_for_inference_slot_can_be_cancelled(self):
        stop = threading.Event()
        with inference_slot(self.settings):
            timer = threading.Timer(.2, stop.set)
            timer.start()
            try:
                with self.assertRaises(SystemExit):
                    with inference_slot(self.settings, stop=stop):
                        self.fail('não pode adquirir a vaga ocupada')
            finally:
                timer.join(5)

    def test_worker_heartbeat_and_recovery_work_while_waiting_for_summary(self):
        install_fake_model(self.settings.models)
        store = Store(self.settings.state)
        job_id = 'f' * 32
        store.enqueue(job_id, 'fixture', 'fixture', '/fixture.wav', 'fixture.wav',
                      effective_config('fixture-revision'))
        env = dict(os.environ, WHISPER_BOX_STATE=str(self.settings.state),
                   WHISPER_BOX_INPUT=str(self.settings.inputs), WHISPER_BOX_OUTPUT=str(self.settings.outputs),
                   WHISPER_BOX_MODELS=str(self.settings.models))
        with inference_slot(self.settings), (self.settings.state / 'worker.log').open('w') as log:
            for attempt in (1, 2):
                process = subprocess.Popen([sys.executable, '-m', 'whisper_box', 'worker'], env=env,
                                           stdout=subprocess.DEVNULL, stderr=log)
                try:
                    deadline = time.monotonic() + 10
                    while True:
                        job = store.get(job_id)
                        if job['status'] == 'running' and job['attempts'] == attempt:
                            break
                        self.assertIsNone(process.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(.05)
                    self.assertTrue(worker_health(self.settings)['healthy'])
                finally:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                self.assertEqual(process.returncode, 0)
                self.assertEqual(store.get(job_id)['status'], 'running')
                self.assertFalse((self.settings.state / 'heartbeat.json').exists())
        self.assertNotIn('model_loaded', (self.settings.state / 'worker.log').read_text())
        self.assertEqual(store.get(job_id)['interruptions'], 1)
