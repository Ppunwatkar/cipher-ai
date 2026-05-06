from fastapi import FastAPI, Request, UploadFile, File
            "label": label,
            "response": answer
        }

    except Exception as e:

        return {
            "ok": False,
            "msg": str(e)
        }


@app.post("/rag/upload")
async def rag_upload(file: UploadFile = File(...)):

    try:

        filename = f"{uuid.uuid4()}_{file.filename}"

        file_path = f"uploads/{filename}"

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        ingest_pdf(file_path)

        return {
            "ok": True,
            "filename": filename
        }

    except Exception as e:

        return {
            "ok": False,
            "msg": str(e)
        }


@app.get("/rag/files")
async def rag_files():

    return {
        "files": os.listdir("uploads")
    }


@app.delete("/rag/delete")
async def rag_delete(request: Request):

    data = await request.json()

    filename = data["filename"]

    file_path = f"uploads/{filename}"

    delete_document(file_path)

    if os.path.exists(file_path):
        os.remove(file_path)

    return {
        "ok": True
    }
