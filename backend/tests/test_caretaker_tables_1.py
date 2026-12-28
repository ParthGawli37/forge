import pytest
from testforge.transfer.tables import read_table, TransferError

def test_all_empty_rows_raises_transfer_error():
    # CSV data consisting only of empty lines
    data = b"\n\n"
    with pytest.raises(TransferError, match="The file has no rows"):
        read_table("empty.csv", data)
