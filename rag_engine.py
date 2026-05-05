import os
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma

DB_DIR = "vector_db"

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

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=500,
            chunk_overlap=50
        )

        chunks = splitter.split_documents(docs)

        for c in chunks:
            c.metadata["source"] = file_path

        db = get_db()
        db.add_documents(chunks)
        db.persist()

        return True

    except Exception as e:
        print("RAG INGEST ERROR:", e)
        return False


def delete_document(file_path):
    try:
        db = get_db()
        db._collection.delete(where={"source": file_path})
        return True
    except Exception as e:
        print("RAG DELETE ERROR:", e)
        return False


def query_rag(query):
    try:
        db = get_db()
        docs = db.similarity_search(query, k=3)

        if not docs:
            return "No relevant knowledge found."

        context = "\n\n".join([d.page_content for d in docs])

        return f"📚 Based on uploaded knowledge:\n\n{context[:2000]}"

    except Exception as e:
        return f"RAG ERROR: {str(e)}"
