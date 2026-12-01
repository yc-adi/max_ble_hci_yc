#!/bin/sh
# Decode every capture. Needs digital.csv in each run folder
# (--export-csv, or export it from the .sal in Logic 2).
cd "$(dirname "$0")" || exit 1
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 001_3DH5_1013_r1/digital.csv --tx-count 1351 --rx-count 518 --payload-len 1013 > 001_3DH5_1013_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 002_3DH5_1019_r1/digital.csv --tx-count 1337 --rx-count 1130 --payload-len 1019 > 002_3DH5_1019_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 003_3DH5_1014_r1/digital.csv --tx-count 1337 --rx-count 1317 --payload-len 1014 > 003_3DH5_1014_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 004_3DH5_1004_r1/digital.csv --tx-count 1339 --rx-count 1323 --payload-len 1004 > 004_3DH5_1004_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 005_3DH5_1015_r1/digital.csv --tx-count 1338 --rx-count 971 --payload-len 1015 > 005_3DH5_1015_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 006_3DH5_1018_r1/digital.csv --tx-count 1336 --rx-count 1302 --payload-len 1018 > 006_3DH5_1018_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 007_3DH5_1012_r1/digital.csv --tx-count 1339 --rx-count 1288 --payload-len 1012 > 007_3DH5_1012_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 008_3DH5_1017_r1/digital.csv --tx-count 1672 --rx-count 1068 --payload-len 1017 > 008_3DH5_1017_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 009_3DH5_997_r1/digital.csv --tx-count 1340 --rx-count 728 --payload-len 997 > 009_3DH5_997_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 010_3DH5_1014_r2/digital.csv --tx-count 1680 --rx-count 1651 --payload-len 1014 > 010_3DH5_1014_r2_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 011_3DH5_1005_r1/digital.csv --tx-count 1683 --rx-count 657 --payload-len 1005 > 011_3DH5_1005_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 012_3DH5_1013_r2/digital.csv --tx-count 1338 --rx-count 502 --payload-len 1013 > 012_3DH5_1013_r2_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 013_3DH5_1020_r1/digital.csv --tx-count 1675 --rx-count 1651 --payload-len 1020 > 013_3DH5_1020_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 014_3DH5_1021_r1/digital.csv --tx-count 1337 --rx-count 307 --payload-len 1021 > 014_3DH5_1021_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 015_3DH5_1016_r1/digital.csv --tx-count 1336 --rx-count 1258 --payload-len 1016 > 015_3DH5_1016_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 016_3DH5_1015_r2/digital.csv --tx-count 1668 --rx-count 1200 --payload-len 1015 > 016_3DH5_1015_r2_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 017_3DH5_1021_r2/digital.csv --tx-count 1698 --rx-count 398 --payload-len 1021 > 017_3DH5_1021_r2_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 018_2DH5_675_r1/digital.csv --tx-count 1676 --rx-count 1663 --payload-len 675 > 018_2DH5_675_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 019_2DH5_677_r1/digital.csv --tx-count 1345 --rx-count 1336 --payload-len 677 > 019_2DH5_677_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 020_2DH5_678_r1/digital.csv --tx-count 1683 --rx-count 1669 --payload-len 678 > 020_2DH5_678_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 021_2DH5_676_r1/digital.csv --tx-count 1700 --rx-count 1686 --payload-len 676 > 021_2DH5_676_r1_decode.txt
python3 /home/yc/ws/saleae_tools/bt_rx_decode.py 022_2DH5_679_r1/digital.csv --tx-count 1680 --rx-count 1666 --payload-len 679 > 022_2DH5_679_r1_decode.txt
