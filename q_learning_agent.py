import pickle
import random


class QLearningAgent:
    def __init__(self, alpha=0.1, gamma=0.9, epsilon=1.0, epsilon_min=0.05, epsilon_decay=0.85):
        self.alpha = alpha                  # Learning rate (how fast new experience updates old scores)
        self.gamma = gamma                  # Discount factor (how much future congestion matters)
        self.epsilon = epsilon              # Exploration rate (1.0 = 100% random at start)
        self.epsilon_min = epsilon_min      # Minimum exploration during training
        self.epsilon_decay = epsilon_decay  # How fast randomness decreases after each episode
        self.q_table = {}                   # Maps state tuple -> [score_for_NS_green, score_for_EW_green]

    def get_q_values(self, state):
        if state not in self.q_table:
            self.q_table[state] = [0.0, 0.0]
        return self.q_table[state]

    def choose_action(self, state):
        # Explore randomly with probability epsilon; otherwise pick the highest-scoring action
        if random.random() < self.epsilon:
            return random.choice([0, 1])
        q_values = self.get_q_values(state)
        return 0 if q_values[0] >= q_values[1] else 1

    def learn(self, state, action, reward, next_state):
        q_values = self.get_q_values(state)
        next_max = max(self.get_q_values(next_state))
        # Standard Q-Learning update rule
        q_values[action] = q_values[action] + self.alpha * (
            reward + self.gamma * next_max - q_values[action]
        )

    def decay_epsilon(self):
        self.epsilon = max(self.epsilon_min, self.epsilon * self.epsilon_decay)

    def save(self, filepath="q_table.pkl"):
        with open(filepath, "wb") as f:
            pickle.dump(self.q_table, f)

    def load(self, filepath="q_table.pkl"):
        with open(filepath, "rb") as f:
            self.q_table = pickle.load(f)
