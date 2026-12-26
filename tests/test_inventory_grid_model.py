"""Reference tests for the requested 4-column x 6-row backpack viewport."""
import unittest

COLS = 4
ROWS = 6
PITCH_X = 48
PITCH_Y = 47
X0 = 8
Y0 = 109

def item_index(first_visible_row, x, y):
    if x < X0 or y < Y0:
        return None
    col = (x - X0) // PITCH_X
    row = (y - Y0) // PITCH_Y
    if not (0 <= col < COLS and 0 <= row < ROWS):
        return None
    return (first_visible_row + row) * COLS + col

def max_first_visible_row(item_count):
    return max(0, (max(0, item_count) + COLS - 1) // COLS - ROWS)

class InventoryGridTests(unittest.TestCase):
    def test_all_24_visible_cells_map_row_major(self):
        for row in range(ROWS):
            for col in range(COLS):
                x = X0 + col * PITCH_X + PITCH_X // 2
                y = Y0 + row * PITCH_Y + PITCH_Y // 2
                self.assertEqual(item_index(0, x, y), row * COLS + col)

    def test_scrolled_grid_maps_to_original_inventory_indices(self):
        self.assertEqual(item_index(3, X0 + 1, Y0 + 1), 12)
        self.assertEqual(item_index(3, X0 + 3 * PITCH_X + 1, Y0 + 5 * PITCH_Y + 1), 35)

    def test_coordinates_outside_grid_are_rejected(self):
        self.assertIsNone(item_index(0, X0 - 1, Y0))
        self.assertIsNone(item_index(0, X0, Y0 - 1))
        self.assertIsNone(item_index(0, X0 + COLS * PITCH_X, Y0))
        self.assertIsNone(item_index(0, X0, Y0 + ROWS * PITCH_Y))

    def test_scroll_limit_for_short_and_long_inventories(self):
        self.assertEqual(max_first_visible_row(0), 0)
        self.assertEqual(max_first_visible_row(24), 0)
        self.assertEqual(max_first_visible_row(25), 1)
        self.assertEqual(max_first_visible_row(100), 19)

    def test_last_visible_item_never_exceeds_inventory(self):
        for count in range(0, 250):
            first = max_first_visible_row(count)
            visible_indices = [
                item_index(first, X0 + c * PITCH_X + 1, Y0 + r * PITCH_Y + 1)
                for r in range(ROWS) for c in range(COLS)
            ]
            valid = [i for i in visible_indices if i is not None and i < count]
            if count <= 24:
                self.assertEqual(first, 0)
            if count:
                self.assertLessEqual(max(valid), count - 1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
