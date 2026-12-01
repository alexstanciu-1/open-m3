from contextlib import contextmanager
import subprocess
import time


@contextmanager
def temporary_db(work):
    data = work / "data"
    socket = work / "db.sock"
    subprocess.run(["mariadb-install-db", "--no-defaults", f"--datadir={data}",
                    "--auth-root-authentication-method=normal", "--skip-test-db"],
                   stdout=subprocess.DEVNULL, check=True)
    with (work / "server.log").open("w+") as log:
        server = subprocess.Popen(["mariadbd", "--no-defaults", f"--datadir={data}",
                                   f"--socket={socket}", f"--pid-file={work}/db.pid",
                                   "--skip-networking", "--innodb-flush-log-at-trx-commit=1"],
                                  stdout=log, stderr=log)
        try:
            for _ in range(400):
                if server.poll() is not None:
                    log.seek(0)
                    raise RuntimeError(log.read())
                if socket.exists() and subprocess.run(
                    ["mariadb-admin", "--no-defaults", f"--socket={socket}", "-uroot", "ping"],
                    capture_output=True).returncode == 0:
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Temporary MariaDB did not start")
            yield socket
        finally:
            if server.poll() is None:
                server.terminate()
            server.wait(timeout=30)
