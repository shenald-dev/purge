from unittest.mock import MagicMock, patch

from purge.core.zombies import find_zombies


def test_find_zombies_with_mocked_psutil():
    mock_proc = MagicMock()
    mock_proc.pid = 9999
    mock_proc.name.return_value = "node"
    mock_proc.cmdline.return_value = ["node", "server.js"]
    mock_proc.cwd.return_value = "/app"
    mock_proc.create_time.return_value = 1000.0

    mock_mem = MagicMock()
    mock_mem.rss = 1024 * 1024 * 250  # 250 MB
    mock_proc.memory_info.return_value = mock_mem
    mock_proc.cpu_percent.return_value = 2.5

    mock_conn = MagicMock()
    mock_conn.status = "LISTEN"
    mock_conn.laddr.port = 3000
    mock_conn.pid = 9999

    with patch("purge.core.zombies.psutil") as mock_ps:
        mock_ps.CONN_LISTEN = "LISTEN"
        mock_ps.net_connections.return_value = [mock_conn]
        mock_ps.Process.return_value = mock_proc
        mock_ps.process_iter.return_value = []

        zombies = find_zombies(target_port=3000)
        assert len(zombies) == 1
        z = zombies[0]
        assert z.pid == 9999
        assert z.name == "node"
        assert z.port == 3000
        assert z.memory_mb == 250.0


def test_missing_psutil():
    with patch("purge.core.zombies.psutil", None):
        assert find_zombies(target_port=3000) == []


def test_find_zombies_target_port_zero_does_not_scan_dev_ports():
    mock_conn = MagicMock()
    mock_conn.status = "LISTEN"
    mock_conn.laddr.port = 3000
    mock_conn.pid = 9999

    with patch("purge.core.zombies.psutil") as mock_ps:
        mock_ps.CONN_LISTEN = "LISTEN"
        mock_ps.net_connections.return_value = [mock_conn]

        zombies = find_zombies(target_port=0)
        assert zombies == []
        mock_ps.process_iter.assert_not_called()
