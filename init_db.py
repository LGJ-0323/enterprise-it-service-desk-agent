import os
import subprocess
from pathlib import Path


if __name__ == "__main__":
    sql_dir = Path(__file__).resolve().parent / "sql"
    mysql_user = os.getenv("MYSQL_USER", "root")
    mysql_password = os.getenv("MYSQL_PASSWORD", "")
    mysql_host = os.getenv("MYSQL_HOST", "localhost")
    mysql_port = os.getenv("MYSQL_PORT", "3306")
    for sql_path in sorted(sql_dir.glob("*.sql")):
        command = [
            "mysql",
            "--default-character-set=utf8mb4",
            f"-h{mysql_host}",
            f"-P{mysql_port}",
            f"-u{mysql_user}",
            f"--execute=source {sql_path.as_posix()}",
        ]
        if mysql_password:
            command.insert(4, f"-p{mysql_password}")
        else:
            command.insert(4, "--password=")
        subprocess.run(command, check=True)
        print(f"Applied SQL script: {sql_path.name}")
    print("Initialized MySQL database: company_it_problem")
