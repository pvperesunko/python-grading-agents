def word_counts(words):
    counts = {}
    for word in words:
        if word:
            key = word.lower()
            counts[key] = counts.get(key, 0) + 1
    return counts
