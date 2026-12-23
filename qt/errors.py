class NoDataError(RuntimeError):
    """The historical database / universe / benchmark has no usable market data. Callers must show a NO_DATA state and never crash or guess."""
