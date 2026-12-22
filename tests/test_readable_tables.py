import pandas as pd
from src.display import number_columns


def test_counts_are_formatted_without_mutating_ids_or_data():
    frame=pd.DataFrame({'Plays':[177913],'Account ID':[139798],'user_id':[139798],
                        'Excluded':[True],'Share':[0.25]})
    configs=number_columns(frame)
    assert set(configs)=={'Plays'}
    assert configs['Plays']['type_config']['format']=='%,d'
    assert frame.Plays.iloc[0]==177913 and frame['Account ID'].iloc[0]==139798
