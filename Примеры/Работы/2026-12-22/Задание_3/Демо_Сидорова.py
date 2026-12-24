def mean_valid(values)
    numbers = [v for v in values if v is not None]
    return sum(numbers) / len(numbers) if numbers else None
