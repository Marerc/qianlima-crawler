from __future__ import annotations


class AppError(Exception):
    code = "app_error"


class AuthError(AppError):
    code = "auth_error"


class NetworkError(AppError):
    code = "network_error"


class DataError(AppError):
    code = "data_error"


class StorageError(AppError):
    code = "storage_error"


class StopRequestedError(AppError):
    code = "stop_requested"
