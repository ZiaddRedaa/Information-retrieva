from collections import Counter
from math import log10, sqrt

from pyspark.sql import SparkSession, functions as F

from ir.query import BooleanQuery


class SparkIndexer:
    def __init__(self):
        self.spark = SparkSession.builder.master("local[2]").appName("Technology IR").config(
            "spark.sql.shuffle.partitions", "4"
        ).getOrCreate()
        self.spark.sparkContext.setLogLevel("ERROR")

    def build(self, documents):
        rows = [(doc.id, " ".join(doc.text.lower().split())) for doc in documents]
        source = self.spark.createDataFrame(rows, ["document", "content"])
        tokens = source.select(
            "document", F.posexplode(F.split("content", " ")).alias("position", "term")
        ).where(F.col("term") != "")
        postings = tokens.groupBy("term", "document").agg(
            F.sort_array(F.collect_list(F.col("position") + 1)).alias("positions")
        )
        index = {}
        for row in postings.orderBy("term").collect():
            index.setdefault(row.term, {})[row.document] = row.positions
        return index


class RetrievalModel:
    def __init__(self, documents, index):
        self.documents = documents
        self.index = index
        self.ids = [doc.id for doc in documents]
        self.terms = list(index)
        self.tf = [[len(index[term].get(doc, ())) for doc in self.ids] for term in self.terms]
        self.weighted = [[self.weight(value) for value in row] for row in self.tf]
        self.df = {term: len(index[term]) for term in self.terms}
        self.idf = {term: log10(len(documents) / count) for term, count in self.df.items()}
        self.tfidf = [
            [value * self.idf[term] for value in row] for term, row in zip(self.terms, self.weighted)
        ]
        self.lengths = [sqrt(sum(value * value for value in column)) for column in zip(*self.tfidf)]
        self.normalized = [
            [value / length if length else 0 for value, length in zip(row, self.lengths)]
            for row in self.tfidf
        ]
        self.term_rows = dict(zip(self.terms, self.normalized))

    @staticmethod
    def weight(count):
        return 1 + log10(count) if count else 0

    def phrase_matches(self, words):
        matches = {}
        for doc, starts in self.index.get(words[0], {}).items():
            following = [set(self.index.get(word, {}).get(doc, ())) for word in words[1:]]
            positions = [
                start for start in starts
                if all(start + offset in valid for offset, valid in enumerate(following, 1))
            ]
            if positions:
                matches[doc] = positions
        return matches

    def search(self, expression):
        query = BooleanQuery(expression)
        candidates, phrases, postings = query.evaluate(self.phrase_matches, set(self.ids))
        weights = {}
        for word, count in Counter(word for phrase in phrases for word in phrase).items():
            weighted = self.weight(count)
            weights[word] = {"term": word, "weighted": weighted, "tfidf": weighted * self.idf.get(word, 0)}
        length = sqrt(sum(row["tfidf"] ** 2 for row in weights.values()))
        for row in weights.values():
            row["normalized"] = row["tfidf"] / length if length else 0

        results = []
        for column, doc in enumerate(self.documents):
            if doc.id not in candidates:
                continue
            score = sum(
                row["normalized"] * self.term_rows[term][column]
                for term, row in weights.items() if term in self.term_rows
            )
            results.append({
                "id": doc.id, "name": doc.name, "score": min(score, 1),
                "matches": [
                    {"phrase": " ".join(phrase), "positions": postings[phrase][doc.id]}
                    for phrase in dict.fromkeys(phrases) if doc.id in postings[phrase]
                ],
            })
        results.sort(key=lambda result: -result["score"])
        return {"length": length, "weights": list(weights.values()), "results": results}

    def tables(self):
        return {
            "documents": [
                {"id": doc.id, "name": doc.name, "words": len(doc.text.split()), "length": length}
                for doc, length in zip(self.documents, self.lengths)
            ],
            "terms": self.terms, "index": self.index, "tf": self.tf, "weighted": self.weighted,
            "df": self.df, "idf": self.idf, "tfidf": self.tfidf, "normalized": self.normalized,
        }
