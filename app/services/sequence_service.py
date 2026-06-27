from datetime import datetime 
from flask import current_app

# -------------------------------
# 1. Counter Engine (Reusable)
# -------------------------------
def get_next_sequence(counter_key):
    counter = current_app.db.counters.find_one_and_update(
        {"_id":counter_key},
        {"$inc":{"sequence_value":1}},
        upsert=True,
        return_document=True
    )
    return counter["sequence_value"]
    

# -------------------------------
# 2. Formatter Engine (Extendable)
# -------------------------------
def format_document_id(metadata, sequence_number):
    """
    metadata is a dictionary
    Example:
    {
        "orgn": "ISRO",
        "office": "BANGALORE",
        "department": HR,
    }
    """


    year = datetime.now().year

    parts = [
        metadata.get("org"),
        metadata.get("office"),
        metadata.get("project"),
        metadata.get("doc_type"),
        metadata.get("classification"),
        metadata.get("part_control"),
        metadata.get("version"),
        str(year),
        f"{sequence_number:04d}"
    ] 

    #remove none values safely 
    parts = [p for p in parts if p]

    return "/".join(parts)

    
# -------------------------------
# 3. Counter Key Builder
# -------------------------------
def build_counter_key(metadata):
    """
    Counter key is unique per:
    office + project + doc_type + year

    Why these 4?
    Each combination gets its OWN sequence starting from 0001.

    Example:
    SSPL_MARS-TL_PDR_2026 → 0001, 0002, 0003...
    SSPL_AGNI-X_CDR_2026  → 0001, 0002, 0003...  (separate counter)
    SSPL_MARS-TL_PDR_2027 → 0001, 0002, 0003...  (new year = reset)
    """
    year = datetime.now().year
    key = "_".join([
        metadata.get("office", ""),
        metadata.get("project", ""),
        metadata.get("doc_type", ""),
        str(year)
    ])
    return key


# -------------------------------
# 4. Public Generator Function
# -------------------------------
def generate_document_id(metadata):
    year = datetime.now().year

    #create counter key dynamically
    counter_key = build_counter_key(metadata)

    sequence_number = get_next_sequence(counter_key)

    return format_document_id(metadata, sequence_number)