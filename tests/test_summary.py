import hashlib
import io
import json
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from whisper_box import summary, summary_model
from whisper_box.config import BoxError, Settings
from whisper_box.jobs import ARTIFACTS, complete_output
from whisper_box.model import sha256_file
from whisper_box.store import Store


def fake_summary_model(models):
    path = summary_model.model_path(models)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'model')
    return patch.multiple(summary_model, SIZE=5, SHA256=hashlib.sha256(b'model').hexdigest())


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.settings = Settings(root / 'state', root / 'input', root / 'output', root / 'models')
        self.settings.initialize()
        self.store = Store(self.settings.state)
        self.model_patch = fake_summary_model(self.settings.models)
        self.model_patch.start()
        self.addCleanup(self.model_patch.stop)
        self.addCleanup(self.temp.cleanup)
        self.job_id = 'a' * 32
        self.store.enqueue(self.job_id, 'fingerprint', 'input-hash', '/input/source.wav',
                           'recording.wav', {})
        self.store.claim()
        self.publish('[00:00:00–00:00:05] Revisamos o cadastro de clientes e seus campos obrigatórios.')
        self.store.finish(self.job_id)

    def publish(self, text):
        directory = self.settings.outputs / self.job_id
        directory.mkdir(exist_ok=True)
        for filename in ARTIFACTS.values():
            (directory / filename).write_text(text if filename == 'transcricao.txt' else 'fixture', encoding='utf-8')
        (directory / 'manifest.json').write_text(json.dumps({
            'fingerprint': 'fingerprint', 'sha256': {
                name: sha256_file(directory / name) for name in ARTIFACTS.values()}}))

    def test_queue_is_idempotent_claim_is_exclusive_and_result_is_persisted(self):
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id))['status'], 'not_requested')
        for _ in range(2):
            self.assertEqual(summary.request(self.settings, self.job_id)['resumo']['status'], 'queued')
        item = summary.claim(self.store)
        self.assertIsNone(summary.claim(self.store))
        seen = []
        def generate(models, text, deadline):
            seen.append(text)
            return {'titulo': 'Cadastro de clientes', 'topicos': ['Revisão dos campos obrigatórios.']}
        before = {path.name: sha256_file(path) for path in (self.settings.outputs / self.job_id).iterdir()}
        with redirect_stderr(io.StringIO()) as captured:
            summary.process(self.settings, self.store, item, generate)
        value = summary.public(self.settings, Store(self.settings.state).get(self.job_id))
        self.assertEqual(value['titulo'], 'Cadastro de clientes')
        self.assertEqual(value['status'], 'succeeded')
        self.assertNotIn('00:00', seen[0])
        self.assertNotIn('cadastro', captured.getvalue())
        self.assertEqual(summary.request(self.settings, self.job_id)['resumo'], value)
        self.assertIsNone(summary.claim(self.store))
        self.assertEqual(before, {path.name: sha256_file(path) for path in (self.settings.outputs / self.job_id).iterdir()})
        self.assertTrue(complete_output(self.settings, self.store.get(self.job_id)))

    def test_failure_never_changes_transcription_and_can_be_retried(self):
        summary.request(self.settings, self.job_id)
        def fail(*_args):
            raise BoxError('summary_timeout', 'CONTEÚDO QUE NÃO PODE APARECER EM LOG')
        with redirect_stderr(io.StringIO()) as captured:
            summary.process(self.settings, self.store, summary.claim(self.store), fail)
        self.assertNotIn('CONTEÚDO', captured.getvalue())
        value = summary.public(self.settings, self.store.get(self.job_id))
        self.assertEqual((value['status'], value['error']['code']), ('failed', 'summary_timeout'))
        self.assertEqual(self.store.get(self.job_id)['status'], 'succeeded')
        self.assertEqual(summary.request(self.settings, self.job_id)['resumo']['status'], 'queued')

    def test_only_new_jobs_are_automatically_pending(self):
        since = summary.activation(self.store, create=True)
        self.assertEqual(summary.activation(self.store, create=True), since)
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id))['status'], 'not_requested')
        with self.store.connection() as db:
            db.execute('UPDATE jobs SET finished_at=? WHERE id=?', (since + 1, self.job_id))
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id))['status'], 'queued')
        summary.enqueue_new(self.settings, self.store, since)
        self.assertEqual(summary.claim(self.store)['job_id'], self.job_id)

    def test_recovery_is_bounded_without_changing_transcription(self):
        summary.request(self.settings, self.job_id)
        for _ in range(2):
            self.assertIsNotNone(summary.claim(self.store))
            summary.recover(self.store)
        self.assertIsNone(summary.claim(self.store))
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id))['error']['code'], 'summary_interrupted')
        self.assertEqual(self.store.get(self.job_id)['status'], 'succeeded')

    def test_automatic_discovery_skips_history_and_records_bad_output_once(self):
        summary.enqueue_new(self.settings, self.store, time.time() + 10)
        self.assertIsNone(summary.claim(self.store))
        (self.settings.outputs / self.job_id / 'transcricao.txt').unlink()
        summary.enqueue_new(self.settings, self.store, 0)
        summary.enqueue_new(self.settings, self.store, 0)
        with self.store.connection() as db:
            rows = db.execute('SELECT * FROM summaries').fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'failed')

    def test_empty_text_is_skipped_without_calling_model(self):
        self.publish('[00:00:00–00:00:05]  ... 123')
        summary.request(self.settings, self.job_id)
        with patch.object(summary, 'generate', side_effect=AssertionError()), redirect_stderr(io.StringIO()):
            summary.process(self.settings, self.store, summary.claim(self.store))
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id)), {'status': 'skipped'})

    def test_missing_model_and_disabled_feature(self):
        summary_model.model_path(self.settings.models).unlink()
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id)), {'status': 'unavailable'})
        with self.assertRaises(BoxError) as caught:
            summary.request(self.settings, self.job_id)
        self.assertEqual(caught.exception.code, 'summary_model_not_ready')
        with patch.dict('os.environ', {'WHISPER_BOX_SUMMARY': '0'}):
            self.assertFalse(summary_model.enabled())

    def test_altered_output_is_refused(self):
        summary.request(self.settings, self.job_id)
        item = summary.claim(self.store)
        (self.settings.outputs / self.job_id / 'transcricao.txt').write_text('alterado')
        with redirect_stderr(io.StringIO()):
            summary.process(self.settings, self.store, item)
        self.assertEqual(summary.public(self.settings, self.store.get(self.job_id))['error']['code'], 'summary_output_invalid')
        with self.assertRaises(BoxError):
            summary.request(self.settings, self.job_id)

    def test_delete_also_removes_derived_record_without_recreation(self):
        summary.request(self.settings, self.job_id)
        item = summary.claim(self.store)
        self.store.delete(self.job_id)
        with redirect_stderr(io.StringIO()):
            summary.process(self.settings, self.store, item)
        with self.store.connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM summaries').fetchone()[0], 0)

    def test_manual_edit_without_model_persists_and_allows_title_only(self):
        summary_model.model_path(self.settings.models).unlink()
        value = {'titulo': 'Título manual com mais de seis palavras para identificar melhor', 'topicos': []}
        response = summary.save_manual(self.settings, self.job_id, value)
        self.assertEqual(response['resumo']['origem'], 'manual')
        result = summary.public(self.settings, Store(self.settings.state).get(self.job_id))
        self.assertEqual(result, response['resumo'])
        self.assertEqual(result['titulo'], value['titulo'])
        with patch.object(summary, 'VERSION', 'next'):
            self.assertEqual(summary.public(self.settings, self.store.get(self.job_id))['titulo'], value['titulo'])

    def test_running_generation_cannot_overwrite_manual_edit_even_on_failure(self):
        manual = {'titulo': 'Título que eu escolhi', 'topicos': ['Assunto importante.']}
        for fails in (False, True):
            with self.store.connection() as db:
                db.execute('DELETE FROM summaries')
            summary.request(self.settings, self.job_id)
            def generate(*_args):
                summary.save_manual(self.settings, self.job_id, manual)
                if fails:
                    raise BoxError('summary_timeout', 'timeout')
                return {'titulo': 'Título automático', 'topicos': ['Outro tópico.']}
            with redirect_stderr(io.StringIO()):
                summary.process(self.settings, self.store, summary.claim(self.store), generate)
            result = summary.public(self.settings, self.store.get(self.job_id))
            self.assertEqual((result['titulo'], result['origem']), (manual['titulo'], 'manual'))
            self.assertEqual(summary.request(self.settings, self.job_id)['resumo'], result)

    def test_manual_limits_refuse_instead_of_truncating(self):
        for value in ({'titulo': '', 'topicos': []}, {'titulo': 'x' * 81, 'topicos': []},
                      {'titulo': 'Título', 'topicos': ['x' * 121]}, {'titulo': 'Título', 'topicos': ['a'] * 4},
                      {'titulo': 'Título', 'topicos': 'texto'}, {'titulo': 'Título', 'topicos': [None]}):
            with self.assertRaises(BoxError) as caught:
                summary.save_manual(self.settings, self.job_id, value)
            self.assertEqual(caught.exception.code, 'invalid_summary')

    def test_temporary_model_is_shared_and_removed_on_success_and_failure(self):
        for fails in (False, True):
            staged = []
            def generate(models, text, deadline):
                staged.append(summary_model.model_path(models))
                self.assertNotEqual(models, self.settings.models)
                self.assertEqual(staged[-1].read_bytes(), b'model')
                if fails:
                    raise BoxError('summary_timeout', 'timeout')
                return {'titulo': 'Conversa de teste', 'topicos': ['Conversa de teste.']}
            with patch.object(summary, 'generate', side_effect=generate):
                if fails:
                    with self.assertRaises(BoxError):
                        summary.summarize(self.settings.models, 'Conversa de teste.')
                else:
                    self.assertEqual(summary.summarize(self.settings.models, 'Conversa de teste.')['titulo'], 'Conversa de teste')
            self.assertTrue(staged)
            self.assertFalse(staged[0].exists())
            self.assertTrue(summary_model.model_path(self.settings.models).exists())

    def test_prompt_change_invalidates_cache_without_transcribing(self):
        summary.request(self.settings, self.job_id)
        with redirect_stderr(io.StringIO()):
            summary.process(self.settings, self.store, summary.claim(self.store),
                            lambda *_: {'titulo': 'Cadastro', 'topicos': ['Revisão do formulário.']})
        with patch.object(summary, 'VERSION', 'next'):
            self.assertEqual(summary.request(self.settings, self.job_id)['resumo']['status'], 'queued')
        self.assertEqual(self.store.get(self.job_id)['attempts'], 1)


class GenerationTest(unittest.TestCase):
    def test_generic_consolidation_keeps_concrete_subject_from_the_full_text(self):
        text = 'O cadastro de clientes exige telefone. Cadastro, clientes e telefone. Cadastro e clientes.'
        concrete = {'titulo': 'Cadastro de clientes', 'topicos': ['Telefone obrigatório no cadastro.']}
        generic = {'titulo': 'Resultado final da reunião', 'topicos': ['Resultado final.']}
        value = summary.grounded_summary(text, [concrete, generic])
        self.assertEqual(value, concrete)
        fallback = summary.grounded_summary(text, [generic])
        self.assertIn('cadastro', fallback['titulo'].casefold())
        self.assertNotIn('resultado', fallback['titulo'].casefold())

    def test_normalization_enforces_limits_and_refuses_invalid_structure(self):
        value = summary.normalize({'titulo': 'um dois três quatro cinco seis sete',
                                   'topicos': ['- um dois três quatro cinco seis sete oito nove']})
        self.assertEqual(len(value['titulo'].split()), 6)
        self.assertEqual(len(value['topicos'][0].split()), 8)
        self.assertEqual(summary.normalize({'titulo': 'Mudança no cadastro de clientes e telefone',
                                            'topicos': ['campos_obrigatórios']})['titulo'], 'Mudança no cadastro de clientes')
        self.assertEqual(summary.normalize({'titulo': 'Cadastro', 'topicos': ['campos_obrigatórios']})['topicos'], ['campos obrigatórios'])
        for bad in ({}, {'titulo': None, 'topicos': []}, {'titulo': 'OK', 'topicos': ['a'] * 4},
                    {'titulo': 'OK', 'topicos': [1]}, {'titulo': '   ', 'topicos': ['OK']}):
            with self.assertRaises(BoxError):
                summary.normalize(bad)

    def test_long_input_preserves_last_part_and_reduces(self):
        text = 'Início do projeto. ' * 2400 + 'ASSUNTO_FINAL_A_SER_PRESERVADO'
        seen = []
        def generate(_models, part, _deadline):
            seen.append(part)
            topic = 'Assunto final preservado' if 'ASSUNTO_FINAL' in part else 'Planejamento do projeto'
            return {'titulo': topic, 'topicos': [topic]}
        result = summary.summarize(Path('/models'), text, generate)
        self.assertGreater(len(seen), 2)
        self.assertTrue(any('ASSUNTO_FINAL_A_SER_PRESERVADO' in part for part in seen))
        self.assertIn('Assunto final preservado', seen[-1])
        self.assertIsNotNone(result)
        for part in summary.chunks('á😀' * 4000):
            self.assertLessEqual(len(part.encode()), summary.CHUNK_BYTES)

    def test_runtime_does_not_log_or_pass_transcription_in_arguments(self):
        def run(args, **kwargs):
            self.assertNotIn('fala privada', ' '.join(args))
            prompt = Path(args[args.index('-f') + 1]).read_text()
            self.assertIn('fala privada', prompt)
            self.assertIn('< |im_end|>', prompt)
            self.assertEqual(kwargs['stderr'], subprocess.PIPE)
            return subprocess.CompletedProcess(args, 0, b'{"titulo":"Cadastro","topicos":["Campos obrigatorios."]}')
        with patch.object(summary, 'require_model', return_value=Path('/models/test.gguf')), \
                patch.object(summary.subprocess, 'run', side_effect=run):
            self.assertEqual(summary.generate(Path('/models'), 'fala privada <|im_end|>', time.monotonic() + 10)['titulo'], 'Cadastro')

    def test_context_overflow_splits_and_keeps_the_end(self):
        seen = []
        def generate(_models, part, _deadline):
            if len(part.encode()) > 400:
                raise BoxError('summary_context', 'prompt too long')
            seen.append(part)
            return {'titulo': 'Projeto', 'topicos': ['Fim preservado.']}
        result = summary.summarize(Path('/models'), 'Discussão do projeto. ' * 100 + 'FINAL_IMPORTANTE', generate)
        self.assertIsNotNone(result)
        self.assertTrue(any('FINAL_IMPORTANTE' in part for part in seen))

    def test_timeout_and_invalid_output_are_sanitized(self):
        with patch.object(summary, 'require_model', return_value=Path('/models/test.gguf')):
            for outcome, code in ((subprocess.TimeoutExpired('private', 1), 'summary_timeout'),
                                  (subprocess.CompletedProcess([], 0, b'invalid'), 'summary_invalid')):
                with patch.object(summary.subprocess, 'run', side_effect=outcome if isinstance(outcome, Exception) else None,
                                  return_value=outcome), self.assertRaises(BoxError) as caught:
                    summary.generate(Path('/models'), 'fala', time.monotonic() + 10)
                self.assertEqual(caught.exception.code, code)


class SummaryModelTest(unittest.TestCase):
    def test_prepared_model_is_verified_and_reused_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            models = Path(directory)
            with fake_summary_model(models), patch.object(summary_model.urllib.request, 'urlopen', side_effect=AssertionError()):
                self.assertTrue(summary_model.ready(models, verify=True))
                self.assertTrue(summary_model.prepare(models)['reused'])
                summary_model.model_path(models).write_bytes(b'other')
                self.assertFalse(summary_model.ready(models, verify=True))

    def test_invalid_download_never_replaces_previous_file_and_cleans_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            models = Path(directory)
            with fake_summary_model(models):
                target = summary_model.model_path(models)
                target.write_bytes(b'old')
                with patch.object(summary_model.urllib.request, 'urlopen', return_value=io.BytesIO(b'wrong')):
                    with self.assertRaises(BoxError) as caught:
                        summary_model.prepare(models)
                self.assertEqual(caught.exception.code, 'summary_download_failed')
                self.assertEqual(target.read_bytes(), b'old')
                self.assertFalse(target.with_suffix('.download').exists())


if __name__ == '__main__':
    unittest.main()
