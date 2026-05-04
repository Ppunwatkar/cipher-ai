import os
from langchain.document_loaders import PyPDFLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.embeddings import HuggingFaceEmbeddings
from langchain.vectorstores import Chroma

DB_DIR = "vector_db"

embedding = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")


def get_vectorstore():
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

    for chunk in chunks:
        chunk.metadata["source"] = file_path

    db = get_vectorstore()
    db.add_documents(chunks)
    db.persist()


def delete_document(file_path):
    db = get_vectorstore()
    db._collection.delete(where={"source": file_path})


def query_rag(query):
    db = get_vectorstore()
    retriever = db.as_retriever(search_kwargs={"k": 3})

    docs = retriever.get_relevant_documents(query)

    context = "\n\n".join([doc.page_content for doc in docs])

    return f"📚 Context-Based Answer:\n\n{context[:2000]}"
