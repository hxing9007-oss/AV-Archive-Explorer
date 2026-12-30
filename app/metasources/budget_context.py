from contextvars import ContextVar
DEADLINE=ContextVar('metadata_request_deadline',default=None)
CANCEL=ContextVar('metadata_request_cancel',default=None)
