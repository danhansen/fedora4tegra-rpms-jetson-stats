"""RPM integration tests: mocked side effects, no live hardware access."""
import contextlib
import io
import sys
import tempfile
from pathlib import Path
import unittest
from unittest import mock

from jtop import __main__ as cli
from jtop import JtopException, jetson_config, jtop, service
from jtop.core import config, fan, jetson_clocks, jetson_variables


class PackagingTests(unittest.TestCase):
    def test_module_eeprom_precedes_raw_bus_probes(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(jetson_variables, 'Path', return_value=Path(folder)), \
                mock.patch.object(jetson_variables, 'SMBus') as smbus:
            field = Path(folder) / 'module7/nvmem'
            field.parent.mkdir()
            for board in ('2888-0004', '3668-0000'):
                part = '699-8' + board + '-400 M.0'
                field.write_bytes(bytes(20) + part.encode().ljust(29, b'\0'))
                self.assertEqual(jetson_variables.get_part_number(), (part, 'p' + board))
            for bad in (bytes(49), bytes(48), b'\xff' * 49):
                field.write_bytes(bad)
                self.assertEqual(jetson_variables.get_part_number(), ('', ''))
            smbus.assert_not_called()

    def test_ambiguous_or_unreadable_module_never_triggers_bus_scan(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(jetson_variables, 'Path', return_value=Path(folder)), \
                mock.patch.object(jetson_variables, 'RAW_FILES', []), \
                mock.patch.object(jetson_variables, 'SMBus') as smbus:
            root = Path(folder)
            (root / 'module1').mkdir()
            self.assertEqual(jetson_variables.get_part_number(), ('', ''))
            (root / 'module2').mkdir()
            for i in (1, 2):
                part = f'699-83668-000{i}-400 M.0'
                (root / f'module{i}/nvmem').write_bytes(bytes(20) + part.encode().ljust(29, b'\0'))
            self.assertEqual(jetson_variables.get_part_number(), ('', ''))
            self.assertEqual(jetson_variables.get_jetson_raw_output(), {})
            with mock.patch.object(Path, 'iterdir', side_effect=PermissionError):
                self.assertEqual(jetson_variables.get_part_number(), ('', ''))
                self.assertEqual(jetson_variables.get_jetson_raw_output(), {})
            smbus.assert_not_called()

    def test_legacy_part_probe_without_a_module_provider(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(jetson_variables, 'Path', return_value=Path(folder)), \
                mock.patch.object(jetson_variables, 'SMBus') as smbus:
            (Path(folder) / 'module-control').mkdir()
            part = '699-82888-0004-400 M.0'
            smbus.return_value.read_i2c_block_data.return_value = part.encode().ljust(29, b'\0')
            self.assertEqual(jetson_variables.get_part_number(), (part, 'p2888-0004'))
            smbus.assert_called_once()

    def test_clock_inventory_has_a_separate_timeout(self):
        with mock.patch.object(jetson_clocks, 'Command') as command:
            command.return_value.return_value = []
            clocks = mock.Mock(_jetson_clocks_bin='jetson_clocks')
            self.assertEqual(jetson_clocks.JetsonClocksService.show(clocks), {})
            command.assert_called_once_with(['jetson_clocks', '--show'])
            command.return_value.assert_called_once_with(timeout=10.0)
            self.assertEqual(jetson_clocks.COMMAND_TIMEOUT, 3.0)

    def test_missing_dpkg_is_not_an_l4t_installation(self):
        with mock.patch.object(jetson_variables.os.path, 'isfile', return_value=False), \
                mock.patch.object(jetson_variables.Command, '__call__',
                                  side_effect=FileNotFoundError('dpkg')):
            self.assertFalse(jetson_variables.check_dpkg_nvidia_l4t_core())
            self.assertEqual(jetson_variables.get_nvidia_l4t(), '')

    def test_debian_detection_still_works(self):
        with mock.patch.object(jetson_variables.Command, '__call__',
                               return_value=['nvidia-l4t-core\tinstall']):
            self.assertTrue(jetson_variables.check_dpkg_nvidia_l4t_core())

    def test_fan_telemetry_survives_concurrent_cooling_and_old_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            # No discovery, service manager, live hardware or real client.
            server = service.MonitorFanService.__new__(service.MonitorFanService)
            root = Path(directory)
            pwm = root / 'pwm1'
            rpm = root / 'fan1_input'
            policy = root / 'policy'
            pwm.write_text('153')
            rpm.write_text('3500')
            policy.write_text('step_wise')
            server._nvfancontrol = False
            server._fan_list = {'pwmfan': {'pwm': [str(pwm)], 'rpm': [str(rpm)],
                                          'profile': ['manual']}}
            server._thermal_zones = {'pwmfan': {directory: 'step_wise'}}
            server._config = {'fan': {'pwmfan': {'profile': 'manual', 'speed': [40, 0]}}}
            server.initialization()
            self.assertEqual(pwm.read_text(), '153')
            before = server.get_status()
            pwm.write_text('204')
            clocks = mock.Mock(_fan=server)
            jetson_clocks.JetsonClocksService._fix_fan(clocks, before)
            with self.assertLogs('jtop.core.fan', 'WARNING'):
                self.assertFalse(server.set_profile('pwmfan', 'manual'))
                self.assertFalse(server.set_speed('pwmfan', 0, 0))
            self.assertEqual(policy.read_text(), 'step_wise')
            self.assertEqual(pwm.read_text(), '204')
            self.assertEqual(server.get_status()['pwmfan']['rpm'], [3500])
            self.assertEqual(before['pwmfan']['profile'], 'external')

            client = fan.Fan()
            queue = mock.Mock()
            client._initialize(queue, server.get_configs())
            client._update(server.get_status())
            self.assertEqual(client.all_profiles('pwmfan'), ['external'])
            with self.assertRaises(JtopException):
                client.set_speed('pwmfan', 10)
            session = mock.Mock(fan=client, jetson_clocks=None, nvpmodel=None)
            self.assertEqual(list(jtop.restore(session)), [(True, 'Clear jtop configuration file')])
            queue.put.assert_not_called()

    def test_cleanup_does_not_suppress_body_errors_or_interrupts(self):
        handle = mock.Mock()
        handle.close.side_effect = ValueError('worker')
        self.assertFalse(jtop.__exit__(handle, RuntimeError, RuntimeError(), mock.Mock()))
        self.assertFalse(jtop.__exit__(handle, None, None, None))
        for signal in (KeyboardInterrupt, SystemExit):
            handle.close.side_effect = signal
            with self.assertRaises(signal):
                jtop.__exit__(handle, None, None, None)

    def test_fhs_state(self):
        self.assertEqual(config.get_config_service(), '/var/lib/jtop')
        self.assertEqual(config.get_config_service('/tmp/jtop-test'), '/tmp/jtop-test')

    def test_auto_install_does_not_start_service(self):
        with mock.patch.object(cli.os, 'system', side_effect=AssertionError('systemctl')), \
                mock.patch.object(cli.os, 'geteuid', return_value=0):
            cli._auto_install_if_needed()

    def test_explicit_installer_only_prints_instructions(self):
        output = io.StringIO()
        with mock.patch.object(sys, 'argv', ['jtop', '--install-service']), \
                mock.patch.object(cli, 'JtopServer', side_effect=AssertionError('daemon')), \
                mock.patch.object(service.os, 'system', side_effect=AssertionError('systemctl')), \
                contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as result:
                cli.main()
        self.assertEqual(result.exception.code, 0)
        self.assertIn('systemctl enable --now jtop.service', output.getvalue())

    def test_rpm_management_helpers_cannot_mutate_system(self):
        # Deny system commands, copies, filesystem writes and group changes.
        with mock.patch('builtins.open', side_effect=AssertionError('file write')), \
                mock.patch.object(service.sp, 'call', side_effect=AssertionError('command')), \
                mock.patch.object(service.os, 'system', side_effect=AssertionError('systemctl')), \
                mock.patch.object(service.os, 'remove', side_effect=AssertionError('remove')), \
                mock.patch.object(service.os, 'symlink', side_effect=AssertionError('symlink')), \
                mock.patch.object(service, 'copyfile', side_effect=AssertionError('copy')), \
                mock.patch.object(jetson_variables, 'copyfile', side_effect=AssertionError('copy')), \
                mock.patch.object(jetson_config, 'Command', side_effect=AssertionError('pip')):
            for function in (service.install_service, service.uninstall_service,
                             service.set_service_permission, service.unset_service_permission,
                             jetson_variables.install_variables, jetson_variables.uninstall_variables,
                             jetson_config.update_jtop, jetson_config.fix_jtop_all):
                self.assertIsInstance(function(), str)


if __name__ == '__main__':
    unittest.main()
