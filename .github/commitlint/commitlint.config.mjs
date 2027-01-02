// Rules for commit messages and pull request titles, checked by check.sh.
export default {
  extends: ["@commitlint/config-conventional"],
  // Without this, messages such as 'fixup! ...' and 'Revert "..."' would pass.
  // check.sh leaves out merge commits itself.
  defaultIgnores: false,
  // Conventional Commits does not require these, and Dependabot's messages
  // ("Bump ...", with long links) break them.
  rules: {
    "subject-case": [0],
    "body-max-line-length": [0],
    "footer-max-line-length": [0],
  },
};
