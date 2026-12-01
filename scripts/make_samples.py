"""Regenerate the four sample documents (original text written for this project).

Needs requirements-dev.txt (reportlab).
"""
import csv
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parent.parent / "sample_docs"

PDF_PAGES = [
    ("Machine Learning Fundamentals", [
        "Machine learning is a branch of artificial intelligence in which a program learns patterns from data instead of following rules written by hand. A model is trained on examples and then used to make predictions about examples it has not seen before.",
        "There are three main types of machine learning. Supervised learning trains on labelled examples, such as emails marked as spam or not spam. Its two common tasks are classification, which predicts a category, and regression, which predicts a number.",
        "Unsupervised learning works with unlabelled data and looks for structure in it. Clustering groups similar items together, and dimensionality reduction compresses many features into fewer ones.",
        "Reinforcement learning trains an agent that takes actions in an environment and receives rewards or penalties. Over many attempts, the agent learns a policy that increases its total reward.",
    ]),
    ("Training and Evaluating Models", [
        "A dataset is usually split into three parts. The training set is used to fit the model, the validation set is used to choose settings called hyperparameters, and the test set is held back for a final, unbiased estimate of performance.",
        "Overfitting happens when a model memorises the training data, including its noise, and then performs poorly on new data. A typical sign is high training accuracy combined with much lower validation accuracy. Common remedies are gathering more data, using a simpler model, applying regularisation, and early stopping.",
        "Underfitting happens when a model is too simple to capture the real pattern, so it performs poorly on both the training data and new data.",
        "Cross-validation gives a more reliable performance estimate on small datasets. In k-fold cross-validation, the data is divided into k parts. The model is trained k times, each time holding out a different part for evaluation, and the k scores are averaged.",
    ]),
]

DOCX_PAGES = [
    ("Neural Networks and Deep Learning", [
        "A neural network is a model made of layers of connected units called neurons. Each neuron multiplies its inputs by weights, adds a bias, and passes the result through an activation function. A network has an input layer, one or more hidden layers, and an output layer. Deep learning refers to networks with many hidden layers.",
        "Activation functions add non-linearity, which lets a network model complex relationships. ReLU outputs zero for negative inputs and returns positive inputs unchanged. The sigmoid function squeezes a value into the range between 0 and 1, and softmax turns a list of scores into probabilities that add up to 1.",
        "Training uses backpropagation to calculate how much each weight contributed to the error. Gradient descent then adjusts the weights in the direction that reduces the loss. The learning rate controls the size of each adjustment. If it is too high, training can become unstable; if it is too low, training is very slow.",
    ]),
    ("Common Architectures", [
        "Convolutional neural networks (CNNs) are widely used for images. They slide small filters across the input to detect local features such as edges, textures and shapes.",
        "Recurrent neural networks (RNNs) process sequences one step at a time and keep a hidden state that carries information forward. They can struggle to remember information across long sequences.",
        "Transformers use a mechanism called self-attention, which lets every token weigh its relationship to every other token in the sequence. Transformers process tokens in parallel and are the basis of most modern large language models.",
        "Dropout is a regularisation technique that randomly switches off a fraction of neurons during training so that the network does not depend too heavily on any single one.",
    ]),
]

TEXT = """# Retrieval-Augmented Generation (RAG)

Retrieval-Augmented Generation, or RAG, is a technique that gives a large language model relevant passages from a document collection before it writes an answer. This lets the model use information that was not in its training data and makes it possible to point to the source of an answer.

## How a RAG pipeline works

First, documents are loaded and split into chunks. Each chunk is converted into an embedding, which is a list of numbers that represents the meaning of the text. The embeddings are stored in a vector database such as ChromaDB. When a user asks a question, the question is embedded in the same way, and the database returns the chunks whose embeddings are most similar. Those chunks are placed in the prompt, and the language model writes an answer based on them.

## Chunking

Chunk size involves a trade-off. Very large chunks mix several topics together, which makes retrieval less precise. Very small chunks may lose the context needed to understand them. A small overlap between neighbouring chunks helps preserve sentences and ideas that fall on a boundary.

## Similarity and thresholds

Cosine similarity measures how closely two embedding vectors point in the same direction. A top-k search returns the k closest chunks even when none of them is relevant, so a RAG system should apply a minimum similarity threshold. When no chunk passes the threshold, the assistant should say that it could not find the answer.

## Limits

RAG reduces hallucination, which is when a model states something false or unsupported, but it does not remove it. The answer can still be wrong if retrieval returns the wrong passage, if the source document is wrong, or if the model ignores its instructions. Users should check important answers against the cited source.
"""

GLOSSARY = [
    ("Accuracy", "Evaluation", "The share of all predictions that are correct. It can be misleading when one class is much more common than the others."),
    ("Precision", "Evaluation", "Of the items the model labelled positive, the share that really are positive."),
    ("Recall", "Evaluation", "Of the items that really are positive, the share the model found."),
    ("F1 score", "Evaluation", "The harmonic mean of precision and recall."),
    ("Confusion matrix", "Evaluation", "A table counting true positives, false positives, true negatives and false negatives."),
    ("Mean squared error", "Evaluation", "A regression loss equal to the average of the squared differences between predictions and true values."),
    ("Epoch", "Training", "One complete pass through the training dataset."),
    ("Batch size", "Training", "The number of training examples processed before the model weights are updated."),
    ("Learning rate", "Training", "A hyperparameter that sets the size of each weight update."),
    ("Regularisation", "Training", "Methods that discourage a model from becoming too complex, such as L1 or L2 penalties."),
    ("Feature", "Data", "A measurable input property that a model uses to make a prediction."),
    ("Label", "Data", "The correct answer attached to a training example in supervised learning."),
    ("Tokenisation", "Language", "Splitting text into smaller units called tokens before a model processes it."),
    ("Embedding", "Language", "A numeric vector that represents the meaning of a word, sentence or other item."),
    ("Fine-tuning", "Language", "Further training a pretrained model on a smaller dataset for a particular task."),
]


def make_pdf():
    styles = getSampleStyleSheet()
    story = []
    for index, (title, paragraphs) in enumerate(PDF_PAGES):
        if index:
            story.append(PageBreak())
        story.append(Paragraph(title, styles["Title"]))
        for text in paragraphs:
            story += [Paragraph(text, styles["BodyText"]), Spacer(1, 10)]
    SimpleDocTemplate(str(OUT / "ml_fundamentals.pdf"), pagesize=A4).build(story)


def make_docx():
    document = Document()
    for index, (title, paragraphs) in enumerate(DOCX_PAGES):
        if index:
            document.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        document.add_heading(title, level=1)
        for text in paragraphs:
            document.add_paragraph(text)
    document.save(OUT / "neural_networks.docx")


def main():
    OUT.mkdir(exist_ok=True)
    make_pdf()
    make_docx()
    (OUT / "rag_guide.md").write_text(TEXT, encoding="utf-8", newline="\n")
    with open(OUT / "ml_glossary.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["term", "category", "definition"])
        writer.writerows(GLOSSARY)
    print("Created:", ", ".join(sorted(p.name for p in OUT.iterdir())))


if __name__ == "__main__":
    main()
