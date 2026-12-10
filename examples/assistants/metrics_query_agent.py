"""Ask questions about a sales CSV in plain English.

The model does not write code: it returns a structured query (metric,
column, optional group-by and filter) that is validated against the CSV's
columns and an allowlist of aggregations, then executed with plain pandas
calls.
"""

import sys
from typing import Literal, Optional

import pandas as pd
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ValidationError


class MetricQuery(BaseModel):
    aggregation: Literal["sum", "mean", "count", "min", "max", "median"]
    column: str
    group_by: Optional[str] = None
    filter_column: Optional[str] = None
    filter_value: Optional[str] = None


llm = ChatOpenAI(model="gpt-4o-mini", temperature=0).with_structured_output(MetricQuery)


def ask(csv_path: str, question: str):
    df = pd.read_csv(csv_path)
    try:
        q = llm.invoke(f"Columns: {', '.join(df.columns)}\nQuestion: {question}")
    except ValidationError as exc:
        raise ValueError("model returned an invalid query") from exc
    for col in (q.column, q.group_by, q.filter_column):
        if col is not None and col not in df.columns:
            raise ValueError(f"unknown column {col!r}")
    if q.filter_column:
        df = df[df[q.filter_column].astype(str) == str(q.filter_value)]
    target = df.groupby(q.group_by)[q.column] if q.group_by else df[q.column]
    return getattr(target, q.aggregation)()


if __name__ == "__main__":
    print(ask(sys.argv[1], " ".join(sys.argv[2:])))
