"""Readable numeric tables without changing calculation or export values."""
import pandas as pd
import streamlit as st


def number_columns(frame):
    return {column:st.column_config.NumberColumn(str(column),format='%,d')
            for column in frame.columns
            if pd.api.types.is_integer_dtype(frame[column].dtype)
            and not pd.api.types.is_bool_dtype(frame[column].dtype)
            and 'id' not in str(column).lower().split()
            and str(column)!='user_id'}


def readable_dataframe(frame,**kwargs):
    columns=number_columns(frame)
    columns.update(kwargs.pop('column_config',{}))
    return st.dataframe(frame,column_config=columns,**kwargs)
