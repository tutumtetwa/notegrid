from textblob import TextBlob


def analyze_sentiment(text):
    """Returns (label, polarity from -1 to 1). Small polarities count as neutral."""
    polarity = round(float(TextBlob(text[:20000]).sentiment.polarity), 2)
    if polarity > 0.05:
        return "Positive", polarity
    if polarity < -0.05:
        return "Negative", polarity
    return "Neutral", polarity
