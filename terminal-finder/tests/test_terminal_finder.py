import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile


PROJECT = Path(__file__).resolve().parents[1]
WORKFLOW = PROJECT / 'workflow'
sys.path.insert(0, str(WORKFLOW))

import terminal_finder


class TerminalFinderTests(unittest.TestCase):
    def test_finder_path_is_passed_as_one_argument(self):
        with tempfile.TemporaryDirectory(prefix="访达 '目录' ") as folder:
            with patch.object(terminal_finder, 'run', return_value=folder) as run:
                terminal_finder.switch_directory('fi')
            run.assert_called_with('/usr/bin/open', '-b', terminal_finder.ITERM, folder)

    def test_terminal_route_uses_the_foreground_group_leader(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(terminal_finder, 'run', side_effect=[
                '/dev/ttys001', ' 101 101 202\n 203 202 202\n 202 202 202', '',
            ]) as run, patch.object(terminal_finder, 'process_directory', return_value=folder) as cwd:
                terminal_finder.switch_directory('tf')
            cwd.assert_called_once_with(202)
            run.assert_called_with('/usr/bin/open', '-b', terminal_finder.FINDER, folder)

    @unittest.skipUnless(sys.platform == 'darwin', 'Requires the macOS process API')
    def test_process_directory_preserves_the_folder_name(self):
        with tempfile.TemporaryDirectory(prefix="终端 \\'目录'\n") as folder:
            with subprocess.Popen(['/bin/sleep', '30'], cwd=folder) as process:
                try:
                    cwd = terminal_finder.process_directory(process.pid)
                    self.assertTrue(os.path.samefile(cwd, folder))
                finally:
                    process.terminate()

    def test_package_and_keyword_routes_match_the_source(self):
        runtime_files = ('icon.png', 'info.plist', 'terminal_finder.py')
        with ZipFile(PROJECT / 'terminal-finder.alfredworkflow') as package:
            self.assertIsNone(package.testzip())
            self.assertCountEqual(package.namelist(), runtime_files)
            for name in runtime_files:
                self.assertEqual(package.read(name), (WORKFLOW / name).read_bytes())

        info = plistlib.loads((WORKFLOW / 'info.plist').read_bytes())
        objects = {obj['uid']: obj for obj in info['objects']}
        keywords = {obj['config']['keyword']: obj['uid'] for obj in objects.values()
                    if obj['type'] == 'alfred.workflow.input.keyword'}
        self.assertEqual(set(keywords), {'ft', 'fi', 'tf', 'if'})
        self.assertEqual(set(keywords), set(terminal_finder.ROUTES))
        notifications = [obj for obj in objects.values()
                         if obj['type'] == 'alfred.workflow.output.notification']
        notification, = notifications
        self.assertTrue(notification['config']['onlyshowifquerypopulated'])
        for keyword, uid in keywords.items():
            with self.subTest(keyword=keyword):
                destination, = info['connections'][uid]
                action = objects[destination['destinationuid']]
                self.assertEqual(action['type'], 'alfred.workflow.action.script')
                self.assertEqual(action['config']['script'],
                                 f'/usr/bin/python3 terminal_finder.py {keyword}')
                output, = info['connections'][action['uid']]
                self.assertEqual(output['destinationuid'], notification['uid'])
