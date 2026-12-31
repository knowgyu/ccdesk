import sys

if sys.version_info < (3, 8):
    sys.exit("ccdesk는 Python 3.8 이상이 필요해요. 지금은 %d.%d 버전이에요." % sys.version_info[:2])

from ccdesk.cli import main

main()
