"""Check that uploading an existing format cannot overwrite the library file."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest


class UploadFormatsTest(unittest.TestCase):
    def test_existing_format_is_rejected_before_file_save(self):
        source = Path(__file__).resolve().parents[2] / 'cps' / 'editbooks.py'
        tree = ast.parse(source.read_text())
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == 'upload_book_formats')
        module = ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[]))
        saved = []
        messages = []
        incoming = SimpleNamespace(filename='replacement.epub', save=lambda path: saved.append(path))
        env = {
            'config': SimpleNamespace(config_upload_formats='epub', config_check_extensions=False),
            'current_user': SimpleNamespace(role_upload=lambda: True),
            'calibre_db': SimpleNamespace(get_book_format=lambda book_id, fmt: object()),
            'flash': lambda message, **kwargs: messages.append(message),
            '_': lambda text, **kwargs: text % kwargs if kwargs else text,
        }
        exec(compile(module, str(source), 'exec'), env)
        metadata, error = env['upload_book_formats']([incoming], SimpleNamespace(), 1)
        self.assertEqual(saved, [])
        self.assertTrue(error)
        self.assertEqual(metadata, {})
        self.assertTrue(messages)


if __name__ == '__main__':
    unittest.main()
