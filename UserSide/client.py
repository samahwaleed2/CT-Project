"""Interactive TCP client and reusable client API."""

import argparse
import os
import shlex
import socket
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import DEFAULT_PORT, DOWNLOADS, MAX_FILE_SIZE
from protocol import (
    ProtocolError,
    receive_file,
    receive_message,
    send_file,
    send_message,
    sha256_file,
    validate_file_metadata,
    validate_filename,
    validate_username,
)


class ClientError(Exception):
    pass


class IntegrityError(ClientError):
    pass


class Client:
    def __init__(self, host: str, port: int = DEFAULT_PORT, downloads_dir: Path = DOWNLOADS):
        self.socket = socket.create_connection((host, port), timeout=10)
        self.socket.settimeout(None)
        self.reader = self.socket.makefile("rb")
        self.downloads_dir = Path(downloads_dir)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.logged_in = False
        self.username: str | None = None
        self.last_download_hash = ''

    def close(self) -> None:
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.reader.close()
        self.socket.close()

    def _response(self) -> dict:
        message = receive_message(self.reader)
        if message["type"] == "ERROR":
            raise ClientError(message.get("message", "Server error"))
        return message

    def _request(self, kind: str, **fields) -> dict:
        message = {"type": kind, **fields}
        if self.logged_in:
            message["username"] = self.username
        send_message(self.socket, message)
        return self._response()

    @staticmethod
    def _expect(message: dict, kind: str) -> dict:
        if message.get("type") != kind:
            raise ProtocolError(f"Expected {kind}, got {message.get('type')}")
        return message

    def login(self, username: str) -> str:
        validate_username(username)
        response = self._expect(self._request("LOGIN", username=username), "OK")
        self.logged_in = True
        self.username = username
        return response["message"]

    def users(self) -> list[str]:
        return self._expect(self._request("USERS"), "USERS")["users"]

    def files(self) -> list[dict]:
        return self._expect(self._request("LIST_FILES"), "FILES")["files"]

    def run(self, command: str) -> str:
        return self._expect(self._request("RUN", command=command.upper()), "OUTPUT")["output"]

    def upload(self, path: Path) -> dict:
        path = Path(path)
        if not path.is_file():
            raise ClientError(f"Local file not found: {path}")
        filename = validate_filename(path.name)
        size = path.stat().st_size
        if size > MAX_FILE_SIZE:
            raise ClientError(f"File exceeds {MAX_FILE_SIZE} bytes")
        expected = sha256_file(path)
        print(f"Upload: {filename} ({size} bytes)\nLocal SHA-256:  {expected}")
        self._expect(self._request("UPLOAD", filename=filename, size=size, sha256=expected), "READY")
        send_file(self.socket, path, size)
        result = self._response()
        if result.get("type") == "FILE_ERROR":
            raise IntegrityError(f"Upload hash mismatch: expected {result.get('expected')}, got {result.get('actual')}")
        self._expect(result, "FILE_OK")
        if result.get("sha256") != expected:
            raise ProtocolError("Server returned a different SHA-256")
        print(f"Server SHA-256: {result['sha256']}\nUpload OK (hashes match)")
        return result

    def download(self, filename: str) -> Path:
        filename = validate_filename(filename)
        metadata = self._expect(self._request("DOWNLOAD", filename=filename), "FILE_META")
        if metadata.get("filename") != filename:
            raise ProtocolError("Server returned a different filename")
        size, expected = validate_file_metadata(metadata.get("size"), metadata.get("sha256"))
        print(f"Download: {filename} ({size} bytes)\nServer SHA-256: {expected}")
        destination = self.downloads_dir / filename
        temporary = self.downloads_dir / f".download-{uuid.uuid4().hex}"
        try:
            receive_file(self.reader, temporary, size)
            actual = sha256_file(temporary)
            print(f"Local SHA-256:  {actual}")
            if actual != expected:
                send_message(self.socket, {"type": "FILE_ERROR", "username": self.username, "filename": filename, "expected": expected, "actual": actual})
                raise IntegrityError("Download hash mismatch; file was not saved as successful")
            os.replace(temporary, destination)
            send_message(self.socket, {"type": "FILE_OK", "username": self.username, "filename": filename, "sha256": actual})
            self.last_download_hash = actual
            print("Download OK (hashes match)")
            return destination
        finally:
            temporary.unlink(missing_ok=True)

    def logout(self) -> None:
        if self.logged_in:
            self._expect(self._request("LOGOUT"), "BYE")
            self.logged_in = False
            self.username = None


HELP = """users | files | help | logout
upload "<path>"
download "<filename>"
run TIME | HOSTNAME | SERVER_INFO | LIST_FILES"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Communication Technology TCP client")
    parser.add_argument("--host", default="127.0.0.1", help="Server IP address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--username", help="Login name")
    args = parser.parse_args()
    username = args.username or input("Username: ").strip()
    client = None
    try:
        client = Client(args.host, args.port)
        print(client.login(username))
        print("Type help for commands.")
        while True:
            try:
                parts = shlex.split(input(f"{username}> "))
                if not parts:
                    continue
                command = parts[0].lower()
                if command == "users" and len(parts) == 1:
                    print("Online:", ", ".join(client.users()))
                elif command == "files" and len(parts) == 1:
                    files = client.files()
                    print("\n".join(f"{item['name']} ({item['size']} bytes)" for item in files) or "No files")
                elif command == "upload" and len(parts) == 2:
                    client.upload(Path(parts[1]))
                elif command == "download" and len(parts) == 2:
                    print("Saved to:", client.download(parts[1]))
                elif command == "run" and len(parts) == 2:
                    print(client.run(parts[1]))
                elif command == "help" and len(parts) == 1:
                    print(HELP)
                elif command in {"logout", "quit", "exit"} and len(parts) == 1:
                    client.logout()
                    break
                else:
                    print("Check the command. Type help.")
            except (ClientError, ProtocolError, ValueError) as exc:
                print("Error:", exc)
            except EOFError:
                client.logout()
                break
    except (OSError, ClientError, ProtocolError, EOFError, ValueError) as exc:
        print("Connection error:", exc)
        raise SystemExit(1) from exc
    except KeyboardInterrupt:
        print("\nDisconnected.")
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    main()
