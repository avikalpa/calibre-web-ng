#!/usr/bin/env python3
"""Fetch an upstream branch and report divergence without merging or deploying it."""
import argparse
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--upstream', default='https://github.com/janeczku/calibre-web.git')
    parser.add_argument('--branch', default='master')
    args = parser.parse_args()
    base = ['git', '-C', args.repo]
    subprocess.run(base + ['fetch', '--quiet', '--no-tags', args.upstream, args.branch], check=True)
    counts = subprocess.check_output(base + ['rev-list', '--left-right', '--count', 'HEAD...FETCH_HEAD'], text=True).split()
    ahead, behind = map(int, counts)
    print('Fork-only commits:', ahead, 'Upstream commits to review:', behind)
    if behind:
        print('Upstream has changes to review; this check does not merge them.')


if __name__ == '__main__':
    main()
