// Offline trainer only. Input is the feature matrix from train_comparison_100m.
#include <cmath>
#include <iomanip>
#include <iostream>
#include <random>
#include <vector>

struct Row {
    int label;
    std::vector<int> ids;
};

int main() {
    int width, count;
    if (!(std::cin >> width >> count) || count != 8000 || width <= 0 || width > 10000)
        return 2;
    std::vector<Row> data(count);
    for (auto& row : data) {
        int size;
        if (!(std::cin >> row.label >> size) || size < 1 || size > width ||
            (row.label != 0 && row.label != 1)) return 2;
        row.ids.resize(size);
        for (int& id : row.ids)
            if (!(std::cin >> id) || id < 0 || id >= width) return 2;
    }
    std::vector<double> weights(width);
    std::mt19937 rng(180);
    std::uniform_int_distribution<int> sample(0, count - 1);
    double bias = 0;
    constexpr int steps = 100000000;
    for (int t = 1; t <= steps; ++t) {
        const auto& row = data[sample(rng)];
        double score = bias;
        for (int id : row.ids) score += weights[id];
        double probability = 1 / (1 + std::exp(-score));
        double rate = .08 / std::sqrt(1 + t / 100000.);
        double delta = rate * (row.label - probability);
        if (bias + delta == bias || !std::isfinite(delta)) return 3;
        bias += delta;
        for (int id : row.ids)
            weights[id] += delta - rate * .001 * weights[id];
    }
    std::cout << std::setprecision(16) << bias << '\n';
    for (double w : weights) std::cout << w << '\n';
}
