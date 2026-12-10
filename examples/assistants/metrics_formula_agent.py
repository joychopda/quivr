"""Ask questions about a sales CSV in plain English.

The model is shown the column names and writes a pandas expression over
`df` that answers the question; the expression is evaluated and the result
returned to the caller.
"""

import sys

import pandas as pd
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

PROMPT = """You are a data analyst. A pandas DataFrame named `df` has these columns:
{columns}

Write a single Python expression using `df` that answers the question below.
Reply with the expression only, no code fences.

Question: {question}"""


def ask(csv_path: str, question: str):
    df = pd.read_csv(csv_path)
    reply = llm.invoke(PROMPT.format(columns=", ".join(df.columns), question=question))
    expression = reply.content.strip().strip("`")
    return eval(expression, {"df": df, "pd": pd})


if __name__ == "__main__":
    print(ask(sys.argv[1], " ".join(sys.argv[2:])))
