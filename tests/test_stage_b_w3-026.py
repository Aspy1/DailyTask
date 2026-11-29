# ruff: noqa: ANN201, ANN202
"""Isolated regressions for the wave-three UI token scanner fixes."""

import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import check_ui_tokens as checker


class QssSelectorTests(unittest.TestCase):
    def test_single_and_double_braces_report_custom_classes(self):
        for selector in ('TaskCard { padding: 0; }', 'TaskCard {{ padding: 0; }}'):
            with self.subTest(selector=selector):
                findings = checker._find_qss_class_findings(selector)
                self.assertEqual([(kind, name) for kind, name, _ in findings],
                                 [('QSS-CLASS', 'TaskCard')])

    def test_q_prefixed_custom_class_is_not_a_builtin(self):
        findings = checker._find_qss_class_findings('QTaskCard { padding: 0; }')
        self.assertEqual([name for _, name, _ in findings], ['QTaskCard'])

    def test_builtin_selectors_are_allowed(self):
        for name in ('QWidget', 'QPushButton', 'QPlainTextEdit', 'QToolTip'):
            with self.subTest(name=name):
                self.assertEqual(checker._find_qss_class_findings(name + ' { }'), [])

    def test_object_names_are_allowed(self):
        for selector in ('#TaskCard { }', 'QWidget#TaskCard { }', '#TaskCard {{ }}'):
            with self.subTest(selector=selector):
                self.assertEqual(checker._find_qss_class_findings(selector), [])

    def test_python_interpolations_are_not_selectors(self):
        for line in ('f"ERROR {exc}"', 'f"Bearer {key}"', 'f"COM{i}"',
                     'f"CREATE TABLE {TABLE} (id TEXT)"'):
            with self.subTest(line=line):
                self.assertEqual(checker._find_qss_class_findings(line), [])


def token_payload():
    return {
        'colors': {'light': {'bg_base': '#fff'}, 'dark': {'bg_base': '#000'}},
        'controls': {'field_height': 32}, 'layout': {'dialog_width_lg': 420},
        'spacing': {'spacing_sm': 4}, 'radius': {'radius_sm': 3},
        'motion': {'duration_fast': 100}, 'surfaces': {'panel': 'bg_base'},
        'font': {'cn': 'Sans'}, 'sizes': {'SIZE_BODY': 13},
        'text_roles': {'body': {'size': 'SIZE_BODY'}},
    }


class TokenStructureTests(unittest.TestCase):
    def load(self, payload):
        with patch.object(Path, 'read_text', return_value=json.dumps(payload)):
            return checker.load_tokens()

    def test_valid_groups_and_both_theme_values(self):
        names, values = self.load(token_payload())
        self.assertTrue({'bg_base', 'dialog_width_lg', 'cn', 'SIZE_BODY', 'body'} <= names)
        self.assertEqual(values, {'#fff': 'bg_base', '#000': 'bg_base'})

    def test_wrong_root_and_theme_shapes_have_diagnostics(self):
        for payload in ([], {}, {'colors': []}, {'colors': {'light': {}}},
                        {'colors': {'light': {}, 'dark': []}}):
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, 'tokens.json'):
                self.load(payload)

    def test_light_dark_keys_must_match(self):
        payload = token_payload()
        payload['colors']['dark']['bg_extra'] = '#123456'
        with self.assertRaisesRegex(ValueError, 'colors.*(keys|key)'):
            self.load(payload)

    def test_each_optional_group_must_be_an_object(self):
        for group in ('controls', 'layout', 'spacing', 'radius', 'motion',
                      'surfaces', 'font', 'sizes', 'text_roles'):
            payload = token_payload()
            payload[group] = []
            with self.subTest(group=group), self.assertRaisesRegex(ValueError, group):
                self.load(payload)

    def test_non_string_color_values_are_rejected(self):
        for value in (None, [], 12, True):
            payload = token_payload()
            payload['colors']['dark']['bg_base'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'colors.dark.bg_base'):
                self.load(payload)

    def test_documented_legacy_badge_radius_is_accepted(self):
        payload = token_payload()
        for values in payload['colors'].values():
            values['badge_radius'] = 8
        names, values = self.load(payload)
        self.assertIn('badge_radius', names)
        self.assertEqual(values, {'#fff': 'bg_base', '#000': 'bg_base'})

    def test_invalid_json_diagnostic_includes_the_file(self):
        with patch.object(Path, 'read_text', return_value='{'), self.assertRaisesRegex(ValueError, 'tokens.json'):
            checker.load_tokens()


class FileCollectionTests(unittest.TestCase):
    def collect(self, paths, walk):
        with (patch.object(checker, 'ROOT', Path('/scan')),
              patch.object(Path, 'resolve', lambda path: Path(os.path.normpath(str(path)))),
              patch.object(Path, 'exists', lambda path: path.name != 'missing.py'),
              patch.object(Path, 'is_dir', lambda path: path.suffix == ''),
              patch('os.walk', side_effect=walk)):
            return checker._collect_files(paths)

    def test_directory_and_explicit_files_are_deduplicated(self):
        def walk(path):
            yield str(path), [], ['widget.py']
        files = self.collect(['src', 'src/widget.py', 'src/../src/widget.py', 'src'], walk)
        self.assertEqual(files, [Path('/scan/src/widget.py')])

    def test_missing_explicit_paths_fail(self):
        with self.assertRaisesRegex(FileNotFoundError, 'missing.py'):
            self.collect(['src/missing.py'], lambda path: [])

    def test_excluded_directories_are_pruned_before_descent(self):
        def walk(path):
            directories = ['.venv', 'build', 'nested']
            yield str(path), directories, ['widget.py', 'README.md']
            self.assertEqual(directories, ['nested'])
            yield str(path / 'nested'), [], ['child.py']
        self.assertEqual(self.collect(['src'], walk),
                         [Path('/scan/src/widget.py'), Path('/scan/src/nested/child.py')])

    def test_explicit_excluded_directory_is_not_walked(self):
        with patch('os.walk') as walk:
            self.assertEqual(self.collect(['src/.venv'], walk), [])
            walk.assert_not_called()


def scan_source(source, names=()):
    path = MagicMock(spec=Path)
    path.name = 'example.py'
    path.read_text.return_value = source
    path.relative_to.return_value = Path('src/example.py')
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = checker._scan_files([path], set(names), {}, False)
    return result, output.getvalue()


class PythonSyntaxTests(unittest.TestCase):
    def kinds(self, source):
        return [kind for kind, _, _ in checker.check_line(source, set(), {}, False)]

    def test_qfont_multiline_whitespace_and_keyword_arguments(self):
        for source in ('QFont (\n "A,B",\n 12,\n 600\n)',
                       'QFont("Family", pointSize=12, weight=600)'):
            with self.subTest(source=source):
                self.assertEqual(checker.find_qfont_sizes(source), ['12'])

    def test_qfont_only_reports_literal_point_size(self):
        for source in ('QFont("Family", SIZE_BODY, 600)', 'QFont("Family", 10 + 2)',
                       'QFont("Family", True)', 'QFont("Family", -1)',
                       'QFont("Family", weight=600)'):
            with self.subTest(source=source):
                self.assertEqual(checker.find_qfont_sizes(source), [])

    def test_qfont_ignores_strings_comments_and_other_names(self):
        for source in ('text = \'QFont("Family", 12)\'', '# QFont("Family", 12)',
                       'MyQFont("Family", 12)'):
            with self.subTest(source=source):
                self.assertEqual(checker.find_qfont_sizes(source), [])

    def test_file_scanner_reports_multiline_qfont_once(self):
        result, output = scan_source('font = QFont(\n    "Family",\n    pointSize=12,\n)\n')
        self.assertEqual(result[1], {'QFONT': 1})
        self.assertIn('example.py:1:', output)

    def test_second_size_dimension_is_checked(self):
        self.assertEqual(self.kinds('widget.setFixedSize(WIDTH, 24)'), ['SIZE-LIT'])

    def test_both_literal_size_dimensions_are_checked(self):
        self.assertEqual(self.kinds('widget.setFixedSize(44, 24)'), ['SIZE-LIT', 'SIZE-LIT'])

    def test_multiline_size_and_keyword_dimensions(self):
        result, _ = scan_source('widget.setMinimumSize (\n    WIDTH,\n    24,\n)\n')
        self.assertEqual(result[1], {'SIZE-LIT': 1})
        self.assertEqual(self.kinds('widget.setMaximumSize(w=WIDTH, h=24)'), ['SIZE-LIT'])

    def test_size_expressions_booleans_and_strings_are_not_literals(self):
        for source in ('widget.setFixedSize(WIDTH, 24 + 2)',
                       'widget.setFixedWidth(20 + 4)', 'widget.setFixedWidth(True)',
                       'text = "widget.setFixedWidth(24)"'):
            with self.subTest(source=source):
                self.assertEqual(self.kinds(source), [])

    def test_file_scanner_preserves_line_exemptions(self):
        result, _ = scan_source('font = QFont(  # token-check: ignore\n    "Family", 12\n)\n')
        self.assertEqual(result[0], 0)


class TokenNameSyntaxTests(unittest.TestCase):
    def test_known_maps_cover_all_exported_token_groups(self):
        for name in ('CONTROLS', 'LAYOUT', 'SPACING', 'RADIUS', 'MOTION',
                     'SURFACES', 'FONT', 'SIZES', 'TEXT_ROLES'):
            with self.subTest(name=name):
                findings = checker._find_token_name_findings(name + "['typo']", set())
                self.assertEqual([key for _, key, _ in findings], ['typo'])

    def test_unrelated_dicts_strings_and_comments_are_ignored(self):
        for source in ("data['bg_custom']", "record['fff']", "# LAYOUT['typo']",
                       'text = "LAYOUT[\'typo\']"'):
            with self.subTest(source=source):
                self.assertEqual(checker._find_token_name_findings(source, set()), [])

    def test_whitespace_and_valid_token_names(self):
        self.assertEqual(checker._find_token_name_findings("LAYOUT [ 'dialog_width_lg' ]", {'dialog_width_lg'}), [])
        findings = checker._find_token_name_findings("LAYOUT [ 'dialog_widht_lg' ]", set())
        self.assertEqual([key for _, key, _ in findings], ['dialog_widht_lg'])

    def test_multiline_subscripts_are_checked_in_the_file(self):
        result, _ = scan_source('width = LAYOUT[\n    "dialog_widht_lg"\n]\n')
        self.assertEqual(result[1], {'TOKEN-NAME': 1})

    def test_color_aliases_are_scoped_and_reassignments_are_respected(self):
        source = ('def first():\n    colors = get_colors()\n    colors["bg_typo"]\n'
                  '    colors = {"bg_custom": 1}\n    colors["bg_custom"]\n'
                  'def second():\n    colors = {"bg_other": 2}\n    colors["bg_other"]\n')
        result, output = scan_source(source)
        self.assertEqual(result[1], {'TOKEN-NAME': 1})
        self.assertIn('bg_typo', output)
        self.assertNotIn('bg_custom', output)
        self.assertNotIn('bg_other', output)

    def test_imported_mapping_aliases_are_checked(self):
        result, _ = scan_source('from src.ui.styles.theme import LAYOUT as dims\nwidth = dims["dialog_widht_lg"]\n')
        self.assertEqual(result[1], {'TOKEN-NAME': 1})
