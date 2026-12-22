from django.test import SimpleTestCase

from apps.documents.words import number_words


class NumberWordsTests(SimpleTestCase):
    def test_numbers(self):
        cases = {
            0: "ноль", 1: "один", 12: "двенадцать", 21: "двадцать один",
            1000: "одна тысяча", 2000: "две тысячи", 5000: "пять тысяч", 11000: "одиннадцать тысяч",
            85000: "восемьдесят пять тысяч", 91000: "девяносто одна тысяча",
            220000: "двести двадцать тысяч", 1250500: "один миллион двести пятьдесят тысяч пятьсот",
        }
        for number, words in cases.items():
            with self.subTest(number=number):
                self.assertEqual(number_words(number), words)
