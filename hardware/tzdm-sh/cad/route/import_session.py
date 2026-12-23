#!/usr/bin/env python3
"""Open the autorouter session that the board started from: import_session.py OUTPUT.kicad_pcb (needs pcbnew).

It places the parts of layout.py, reads start.ses and saves the result for viewing. It never changes the committed board.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / 'shared/gen')]
import board_tools as T  # noqa: E402
import layout as L  # noqa: E402
import pcbnew  # noqa: E402


def main() -> None:
    if len(sys.argv) != 2 or Path(sys.argv[1]).resolve().is_relative_to(HERE.parents[2]):
        raise SystemExit('usage: import_session.py OUTPUT.kicad_pcb, outside hardware/')
    out = sys.argv[1]
    board = T.new_board(L.BOARD_T, 'tzdm-sh routing session', L.REVISION)
    T.place_parts(board, L.VARIANT, L.positions())
    T.outline(board, L.BOARD_X[0], L.BOARD_Y[0], L.BOARD_X[1], L.BOARD_Y[1])
    pcbnew.SaveBoard(out, board)
    board = pcbnew.LoadBoard(out)
    if not pcbnew.ImportSpecctraSES(board, str(HERE / 'start.ses')):
        raise SystemExit('FAIL the session does not import')
    pcbnew.SaveBoard(out, board)
    print(f'{len(board.GetTracks())} tracks and vias in {out}')


if __name__ == '__main__':
    main()
