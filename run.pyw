"""Запуск microN без консольного окна (открывать через pythonw / двойной клик)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from micron.app import main

main()
