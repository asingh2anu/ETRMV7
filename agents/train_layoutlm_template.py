import os
import pandas as pd
import fitz
from datasets import Dataset
from transformers import LayoutLMv3Processor, LayoutLMv3ForSequenceClassification, TrainingArguments, Trainer
from PIL import Image

# Paths
train_csv = "data/train_labels.csv"
val_csv = "data/val_labels.csv"
model_out = "models/layoutlm_template"

# Load labels
train_df = pd.read_csv(train_csv)
val_df = pd.read_csv(val_csv)

labels = {"BOL": 0, "Terminal": 1}
id2label = {0: "BOL", 1: "Terminal"}
label2id = {"BOL": 0, "Terminal": 1}

# Init processor
processor = LayoutLMv3Processor.from_pretrained("microsoft/layoutlmv3-base")

def load_examples(df):
    samples = []
    for _, row in df.iterrows():
        pdf_path = row["filename"]
        label = labels[row["label"]]
        doc = fitz.open(pdf_path)
        page = doc[0]
        text = page.get_text("text")
        words = page.get_text("words")  # x0,y0,x1,y1,text,block_no,...
        boxes = [[w[0], w[1], w[2], w[3]] for w in words]
        encoding = processor(text=text, boxes=boxes, return_tensors="pt", truncation=True, padding="max_length")
        samples.append({"input_ids": encoding["input_ids"][0],
                        "bbox": encoding["bbox"][0],
                        "attention_mask": encoding["attention_mask"][0],
                        "labels": label})
    return Dataset.from_list(samples)

train_ds = load_examples(train_df)
val_ds = load_examples(val_df)

# Model
model = LayoutLMv3ForSequenceClassification.from_pretrained(
    "microsoft/layoutlmv3-base",
    num_labels=2,
    id2label=id2label,
    label2id=label2id
)

# Training args
training_args = TrainingArguments(
    output_dir=model_out,
    evaluation_strategy="epoch",
    save_strategy="epoch",
    learning_rate=5e-5,
    per_device_train_batch_size=2,
    num_train_epochs=5,
    weight_decay=0.01,
    save_total_limit=1,
)

trainer = Trainer(
    model=model,
    args=training_args,
    train_dataset=train_ds,
    eval_dataset=val_ds,
    tokenizer=processor,
)

trainer.train()
model.save_pretrained(model_out)
processor.save_pretrained(model_out)
