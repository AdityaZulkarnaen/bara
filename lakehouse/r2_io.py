"""Iceberg FileIO for small immutable R2 objects, exclusively via the budgeted client."""

from __future__ import annotations

from functools import cached_property
from io import BytesIO
from types import TracebackType

from botocore.exceptions import ClientError
from pyiceberg.io import FileIO, InputFile, OutputFile

from lakehouse import r2
from lakehouse.r2 import R2


class Upload(BytesIO):
    def __init__(self, client: R2, key: str) -> None:
        super().__init__()
        self.client = client
        self.key = key

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if kind is not None:
            super().close()
        else:
            self.close()

    def close(self) -> None:
        if not self.closed:
            data = self.getvalue()
            super().close()
            self.client.put(self.key, data)

    def __del__(self) -> None:
        # Never publish a partially written object from garbage collection.
        super().close()


class Object(InputFile, OutputFile):
    def __init__(self, location: str, client: R2) -> None:
        super().__init__(location)
        prefix = f"s3://{client.bucket}/warehouse/"
        if not location.startswith(prefix) or ".." in location.split("/"):
            raise ValueError("outside the configured R2 warehouse")
        self.key = location.split("/", 3)[3]
        self.client = client
        self._data: bytes | None = None

    def read(self) -> bytes:
        if self._data is None:
            try:
                self._data = self.client.get(self.key)
            except ClientError as exc:
                if exc.response["Error"]["Code"] == "NoSuchKey":
                    raise FileNotFoundError(self.key) from exc
                raise
        return self._data

    def exists(self) -> bool:
        try:
            self.read()
        except FileNotFoundError:
            return False
        return True

    def __len__(self) -> int:
        return len(self.read())

    def open(self, seekable: bool = True) -> BytesIO:
        return BytesIO(self.read())

    def to_input_file(self) -> InputFile:
        return self

    def create(self, overwrite: bool = False) -> Upload:
        # Iceberg generates unique names. R2.put always enforces If-None-Match.
        return Upload(self.client, self.key)


class BudgetFileIO(FileIO):
    @cached_property
    def client(self) -> R2:
        return R2(r2.Settings())

    def new_input(self, location: str) -> Object:
        return Object(location, self.client)

    def new_output(self, location: str) -> Object:
        return Object(location, self.client)

    def delete(self, location: str | InputFile | OutputFile) -> None:
        raise PermissionError("R2 pilot is append-only")
