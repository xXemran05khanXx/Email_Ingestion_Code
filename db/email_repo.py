"""Data access for the emails collection and the SRN counter."""
#this script should in helpe/utils folder
from pymongo import ReturnDocument


class EmailRepo:
    def __init__(self, emails, counters):
        self.emails = emails
        self.counters = counters

    def find_by_message_id(self, message_id):
        return self.emails.find_one({"message_id": message_id})

    def insert(self, document):
        self.emails.insert_one(document)

    def update(self, doc_id, fields):
        self.emails.update_one({"_id": doc_id}, {"$set": fields})

    def find_pending(self, limit):
        return list(self.emails.find({"processing_status": "pending"}).sort("srn", 1).limit(limit))

    def find_mts_to_parse(self, limit):
        return list(self.emails.find(
            {"classification.label": "PO-MTS", "processing_status": "classified"}
        ).sort("srn", 1).limit(limit))

    def find_mto_to_parse(self, limit):
        return list(self.emails.find(
            {"classification.label": "PO-MTO", "processing_status": "classified"}
        ).sort("srn", 1).limit(limit))

    def next_srn(self):
        counter = self.counters.find_one_and_update(
            {"_id": "email_srn"},
            {"$inc": {"sequence": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return counter["sequence"]
