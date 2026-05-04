import os
from langchain_community.document_loaders import PyPDFLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma

DB_DIR = "vector_db"

embedding = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")


def get_db():
    return Chroma(
        persist_directory=DB_DIR,
        embedding_function=embedding
    )


def ingest_pdf(file_path):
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


def delete_document(file_path):
    db = get_db()
    db._collection.delete(where={"source": file_path})


def query_rag(query):
    db = get_db()
    docs = db.similarity_search(query, k=3)

    if not docs:
        return "No relevant knowledge found."

    context = "\n\n".join([d.page_content for d in docs])

    return f"📚 Based on uploaded knowledge:\n\n{context[:2000]}"
