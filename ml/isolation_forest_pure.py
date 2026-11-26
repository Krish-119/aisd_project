"""
Pure-Python Isolation Forest Implementation.

Replaces scikit-learn's IsolationForest to avoid Windows WDAC DLL-blocking issues.
Uses only NumPy — no compiled C extensions required.

Algorithm reference:
  Liu, Fei Tony, Kai Ming Ting, and Zhi-Hua Zhou.
  "Isolation Forest." ICDM 2008.
"""

import numpy as np
from typing import Optional


def _c(n: int) -> float:
    """Average path length of unsuccessful search in a BST (Eq. 1 from the paper)."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    # Euler-Mascheroni constant approximation
    return 2.0 * (np.log(n - 1) + 0.5772156649) - 2.0 * (n - 1) / n


class _IsolationTree:
    """A single isolation tree built by random recursive partitioning."""

    __slots__ = ("left", "right", "split_feature", "split_value", "size", "depth")

    def __init__(self):
        self.left: Optional["_IsolationTree"] = None
        self.right: Optional["_IsolationTree"] = None
        self.split_feature: int = -1
        self.split_value: float = 0.0
        self.size: int = 0
        self.depth: int = 0

    @property
    def is_leaf(self) -> bool:
        return self.left is None

    @staticmethod
    def build(X: np.ndarray, depth: int, max_depth: int, rng: np.random.Generator) -> "_IsolationTree":
        node = _IsolationTree()
        node.size = X.shape[0]
        node.depth = depth

        # Stop splitting: max depth reached, or too few samples
        if depth >= max_depth or X.shape[0] <= 1:
            return node

        n_features = X.shape[1]
        # Pick a random feature
        feat = int(rng.integers(0, n_features))
        col = X[:, feat]
        col_min, col_max = col.min(), col.max()

        # If all values are the same, can't split
        if col_min == col_max:
            return node

        # Pick a random split value between min and max
        split_val = float(rng.uniform(col_min, col_max))

        left_mask = col < split_val
        right_mask = ~left_mask

        # Edge case: if split produces an empty side, this is a leaf
        if left_mask.sum() == 0 or right_mask.sum() == 0:
            return node

        node.split_feature = feat
        node.split_value = split_val
        node.left = _IsolationTree.build(X[left_mask], depth + 1, max_depth, rng)
        node.right = _IsolationTree.build(X[right_mask], depth + 1, max_depth, rng)
        return node

    def path_length(self, x: np.ndarray) -> float:
        """Compute the path length for a single sample."""
        node = self
        depth = 0
        while not node.is_leaf:
            if x[node.split_feature] < node.split_value:
                node = node.left
            else:
                node = node.right
            depth += 1
        # Adjustment for unbuilt subtree
        return depth + _c(node.size)


class PureIsolationForest:
    """
    Pure-Python Isolation Forest for anomaly detection.

    Parameters
    ----------
    n_estimators : int
        Number of isolation trees (default: 100).
    max_samples : int or None
        Number of samples to draw for each tree. None = min(256, n_samples).
    contamination : float
        Expected proportion of anomalies in the training data (default: 0.015).
    random_state : int or None
        Random seed for reproducibility.
    """

    def __init__(
        self,
        n_estimators: int = 100,
        max_samples: Optional[int] = None,
        contamination: float = 0.015,
        random_state: Optional[int] = None,
    ):
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state
        self.trees_ = []
        self.threshold_ = 0.0
        self._n_samples = 0

    def fit(self, X: np.ndarray) -> "PureIsolationForest":
        """Fit the isolation forest on training data X (shape: [n_samples, n_features])."""
        X = np.asarray(X, dtype=np.float64)
        n_samples = X.shape[0]
        self._n_samples = n_samples

        sub_size = self.max_samples or min(256, n_samples)
        max_depth = int(np.ceil(np.log2(max(sub_size, 2))))

        rng = np.random.default_rng(self.random_state)

        self.trees_ = []
        for _ in range(self.n_estimators):
            # Sample a random subset
            indices = rng.choice(n_samples, size=min(sub_size, n_samples), replace=False)
            X_sub = X[indices]
            tree = _IsolationTree.build(X_sub, depth=0, max_depth=max_depth, rng=rng)
            self.trees_.append(tree)

        # Compute anomaly scores on training data to find the threshold
        scores = self.decision_function(X)
        # Threshold: the contamination-quantile
        self.threshold_ = float(np.percentile(scores, 100 * self.contamination))
        return self

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        """
        Compute anomaly scores for each sample.

        Returns an array of scores. More negative = more anomalous.
        (Compatible with sklearn convention: negative = anomaly, positive = normal.)
        """
        X = np.asarray(X, dtype=np.float64)
        avg_path_lengths = np.zeros(X.shape[0])

        for tree in self.trees_:
            for i in range(X.shape[0]):
                avg_path_lengths[i] += tree.path_length(X[i])

        avg_path_lengths /= len(self.trees_)

        # Anomaly score: s(x, n) = 2^(-E[h(x)] / c(n))
        # We return a decision_function-style score where negative = anomaly
        c_n = _c(self._n_samples)
        if c_n == 0:
            return np.zeros(X.shape[0])

        # Raw anomaly score in [0, 1] where 1 = most anomalous
        raw_scores = np.power(2, -avg_path_lengths / c_n)

        # Convert to sklearn-style: 0.5 boundary, negative = anomaly
        # score = -(raw_score - 0.5) → more anomalous = more negative
        return -(raw_scores - 0.5)

    def predict(self, X: np.ndarray) -> np.ndarray:
        """
        Predict anomaly labels.

        Returns: array of +1 (normal) or -1 (anomaly).
        """
        scores = self.decision_function(X)
        predictions = np.ones(X.shape[0], dtype=int)
        predictions[scores < self.threshold_] = -1
        return predictions
