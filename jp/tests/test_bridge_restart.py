import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from emulator import controller


class TestBridgeRestart(unittest.TestCase):
    def test_restart_interrupts_old_command_promptly(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(controller, 'IPC', folder):
            instance = Path(folder)/'bridge_instance.txt'
            instance.write_text('first')
            c = controller.Controller(timeout=8)
            def restart():
                while not (Path(folder)/'cmd.txt').exists():
                    time.sleep(.01)
                instance.write_text('second')
            thread = threading.Thread(target=restart)
            thread.start()
            started = time.time()
            with self.assertRaisesRegex(controller.BridgeError, '重新启动'):
                c.call('PRESSAT', 'BB266E03', 'A', 1, 213301)
            thread.join()
            self.assertLess(time.time()-started, 3)
