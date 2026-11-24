# IR Workbench

Team 02 · Technology

## Run locally

Use Python 3.11 and JDK 17 or 21. Set `JAVA_HOME` to the JDK directory. On this project's Windows machine, the commands are:

```powershell
$env:JAVA_HOME = 'C:\Program Files\Java\jdk-21.0.12.1'
python -m pip install -r requirements.txt
python app.py
```

Open [IR Workbench](http://127.0.0.1:8000) after the terminal reports the address. Startup builds the index for the included Technology dataset. Use `--port` to select a different port or `--dataset` to open a different collection at startup.

```powershell
python app.py --dataset 'D:\Documents\Dataset' --port 8001
```

## Use the interface

- **Query Lab** has guided modes for exact phrase, AND, OR, AND NOT, and NOT. Advanced expressions accept any number of words and phrases combined with uppercase `AND`, `OR`, and `NOT`. Consecutive words form an exact phrase. Double quotes also allow a phrase containing a literal uppercase operator. Precedence is NOT, then AND, then OR. Parentheses override precedence. Results show rank, document, phrase start positions, and similarity. The query vector appears below the results.
- **Documents** lists filenames and word counts. **Vector Lengths** shows each document's L2 vector length. The sidebar also opens the positional index, raw and weighted TF, DF/IDF, TF–IDF, and normalized TF–IDF.
- **Change dataset** accepts multiple files, a browser-selected folder, or an absolute local file or folder path. A successful load replaces the current collection and recalculates all tables. Dataset changes last for the current server run.

TXT, Markdown, CSV, TSV, JSON, HTML, text PDFs, and DOCX are supported. Each file is one document. Folder loads include supported files in subfolders. CSV and TSV contribute cell values, JSON contributes scalar values, and HTML contributes text outside scripts and styles. Text formats accept UTF‑8 and BOM-marked UTF‑16. Image-only PDFs need OCR before import. The total input limit is 25 MB.

## How retrieval works

- The Spark index groups lowercased whitespace-delimited terms by document and collects their 1-based positions. A phrase matches when each successive term occurs exactly one position after the previous one.
- Raw TF counts occurrences in one document. Weighted TF uses `1 + log10(TF)` for nonzero counts. DF counts documents containing the term and `IDF = log10(N / DF)` gives less weight to terms found in more documents.
- TF–IDF multiplies weighted TF by IDF. L2 normalization divides each component by its vector's Euclidean length. The dot product of the normalized document and query vectors gives the cosine similarity used to rank matched documents. Zero-length vectors contribute a score of zero.
- AND intersects the matching document sets and scores using terms from both phrases. AND NOT removes matches of the second phrase and scores using only the first. Technology's `d5` appears in the AND result and is excluded from the AND NOT result.
- OR takes the union of matching document sets. NOT takes the complement within the current collection. Similarity uses terms that are under an even number of NOT operators. A query with only negated phrases returns zero similarity scores.
