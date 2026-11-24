import re


class BooleanQuery:
    operators = {"AND", "OR", "NOT", "(", ")"}
    token_pattern = re.compile(r'"[^"]*"|[()]|[^\s()"]+|"')

    def __init__(self, text):
        self.tokens = iter(self.token_pattern.findall(text))
        self.current = next(self.tokens, None)
        try:
            self.tree = self.parse_or()
            if self.current is not None:
                raise ValueError(f"Unexpected token: {self.current}. Use AND or OR between phrases.")
        except RecursionError as error:
            raise ValueError("The query is nested too deeply.") from error

    def accept(self, token):
        if self.current != token:
            return False
        self.current = next(self.tokens, None)
        return True

    def parse_or(self):
        operands = [self.parse_and()]
        while self.accept("OR"):
            operands.append(self.parse_and())
        return ("OR", operands) if len(operands) > 1 else operands[0]

    def parse_and(self):
        operands = [self.parse_operand()]
        while self.accept("AND"):
            operands.append(self.parse_operand())
        return ("AND", operands) if len(operands) > 1 else operands[0]

    def parse_operand(self):
        negate = False
        while self.accept("NOT"):
            negate = not negate
        if self.accept("("):
            node = self.parse_or()
            if not self.accept(")"):
                raise ValueError("Expected a closing parenthesis.")
        else:
            node = ("phrase", self.parse_phrase())
        return ("NOT", [node]) if negate else node

    def parse_phrase(self):
        token = self.current
        if token == '"':
            raise ValueError("Close the quoted phrase.")
        if token is None or token in self.operators:
            raise ValueError("Expected a word, phrase, or parenthesized expression.")
        if token.startswith('"'):
            self.accept(token)
            words = token[1:-1].lower().split()
            if not words:
                raise ValueError("Quoted phrases cannot be empty.")
            return tuple(words)

        words = []
        while self.current is not None and self.current not in self.operators and not self.current.startswith('"'):
            token = self.current
            words.append(token.lower())
            self.accept(token)
        return tuple(words)

    def evaluate(self, match_phrase, document_ids):
        postings = {}
        positive_phrases = []

        def evaluate_node(node, positive=True):
            operator, operands = node
            if operator == "phrase":
                if operands not in postings:
                    postings[operands] = match_phrase(operands)
                if positive:
                    positive_phrases.append(operands)
                return set(postings[operands])
            if operator == "NOT":
                return document_ids - evaluate_node(operands[0], not positive)
            matches = [evaluate_node(operand, positive) for operand in operands]
            if operator == "AND":
                return set.intersection(*matches)
            return set.union(*matches)

        documents = evaluate_node(self.tree)
        return documents, positive_phrases, postings
