from pymongo.errors import ConfigurationError, OperationFailure, PyMongoError, ServerSelectionTimeoutError

from workforce_store import StoreUnavailable, create_mongo_client, mongo_settings


def check_connection() -> int:
    try:
        uri, database = mongo_settings()
        print("MongoDB settings loaded.")
        with create_mongo_client(uri) as client:
            client.admin.command("ping")
            print("SUCCESS: Connected and authenticated to MongoDB.")
            db = client[database]
            collections = db.list_collection_names()
            print(f"Database '{database}' accessible. Collections: {collections}")
            for name in collections:
                print(f"  - {name}: ~{db[name].estimated_document_count()} documents")
    except StoreUnavailable as exc:
        print(f"FAILED: {exc}")
        return 1
    except ConfigurationError as exc:
        message = str(exc).casefold()
        if any(term in message for term in ("dns", "srv", "nameserver")):
            print("FAILED: Atlas DNS/SRV lookup failed before connecting.")
        else:
            print(f"FAILED: MongoDB rejected the connection configuration ({type(exc).__name__}).")
        return 1
    except ServerSelectionTimeoutError:
        print("FAILED: Timed out reaching a MongoDB server.")
        return 1
    except OperationFailure as exc:
        print(f"FAILED: MongoDB returned an operation error (code {exc.code}).")
        return 1
    except PyMongoError as exc:
        print(f"FAILED: MongoDB connection error ({type(exc).__name__}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(check_connection())
