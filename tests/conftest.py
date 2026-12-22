from datetime import date
import pytest
from src.contracts import typed_rows

@pytest.fixture
def weighted():
    return typed_rows([(date(2026,9,3),a,a,u,t,t,n) for a,u,t,n in [('A',1,'a',3),('A',1,'b',3),('A',2,'a',4),('A',3,'c',4),('B',1,'d',1),('B',2,'e',5)]])
