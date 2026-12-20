#!/usr/bin/env bash
# Shared, testable copy operations used by the post-install setup.
# Keep project-owned assets current while preserving files users have customized.

copy_tree_contents() {
  local source="$1"
  local destination="$2"

  [[ -d "$source" ]] || {
    printf 'Required source directory is missing: %s\n' "$source" >&2
    return 1
  }

  install -d "$destination"
  # Copy the contents, not the source directory itself. This is safe to rerun
  # when the destination already exists and updates project-owned assets.
  cp -a -- "$source/." "$destination/"
}

copy_missing_tree() {
  local source="$1"
  local destination="$2"

  [[ -d "$source" ]] || {
    printf 'Required source directory is missing: %s\n' "$source" >&2
    return 1
  }

  install -d "$destination"
  # Add defaults only where a user has not already created a file or symlink.
  cp -an -- "$source/." "$destination/"
}
