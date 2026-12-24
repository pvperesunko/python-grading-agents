def mean_valid(values):
    numbers = [v for v in values if v]
    return sum(numbers) / len(numbers) if numbers else None
