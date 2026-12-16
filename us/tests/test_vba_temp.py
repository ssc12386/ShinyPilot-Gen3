"""Exercise process setup without starting a game or modifying OS-wide settings."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.name == 'nt', 'VBA-RR runs on Windows')
class EmulatorTempTests(unittest.TestCase):
    def test_each_runtime_and_helper_gets_separate_lua_temporary_files(self):
        from emulator.launcher import VbaProcess
        parent = (os.environ.get('TEMP'), os.environ.get('TMP'))
        with TemporaryDirectory() as tmp, patch('emulator.launcher.subprocess.Popen') as spawn:
            dirs = set()
            for name in ('jp', 'us', 'helper01'):
                runtime = Path(tmp) / name
                with patch.dict(os.environ, GBA_AGENT_IPC_BASE=str(runtime.parent if name.startswith('helper') else runtime),
                                GBA_AGENT_BACKGROUND='0'):
                    helper = str(runtime) if name.startswith('helper') else None
                    v = VbaProcess('test.exe', 'test.gba', tmp, ipc_base=helper)
                    v._spawn(['test.exe', 'test.gba'])
                env = spawn.call_args.kwargs['env']
                self.assertEqual(env['TEMP'], env['TMP'])
                self.assertEqual(Path(env['TEMP']).parent, runtime)
                self.assertTrue(Path(env['TEMP']).is_dir())
                dirs.add(env['TEMP'])
            self.assertEqual(len(dirs), 3)
            self.assertEqual((os.environ.get('TEMP'), os.environ.get('TMP')), parent)
