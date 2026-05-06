import os

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma

DB_DIR = "vector_db"

os.makedirs(DB_DIR, exist_ok=True)

_embedding = None
_db = None


def get_embedding():

    global _embedding

    if _embedding is None:

        _embedding = HuggingFaceEmbeddings(
            model_name="all-MiniLM-L6-v2"
        )

    return _embedding


def get_db():

    global _db

    if _db is None:

        _db = Chroma(
            persist_directory=DB_DIR,
            embedding_function=get_embedding()
        )

    return _db


def ingest_pdf(file_path):

    try:

        loader = PyPDFLoader(file_path)

        docs = loader.load()

        if not docs:
            return False

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=700,
            chunk_overlap=100
        )

        chunks = splitter.split_documents(docs)

        for c in chunks:
            c.metadata["source"] = file_path

        db = get_db()

        db.add_documents(chunks)

        db.persist()

        return True

    except Exception as e:

        print("RAG INGEST ERROR:", str(e))

        return False


def delete_document(file_path):

    try:

        db = get_db()

        db._collection.delete(
            where={"source": file_path}
        )

        db.persist()

        return True

    except Exception as e:

        print("RAG DELETE ERROR:", str(e))

        return False


def query_rag(query, k=3):

    try:

        db = get_db()

        docs = db.similarity_search(query, k=k)

        if not docs:
            return ""

        context = "\n\n".join([
            d.page_content for d in docs
        ])

        return context[:3000]

    except Exception as e:

        print("RAG QUERY ERROR:", str(e))

        return ""
