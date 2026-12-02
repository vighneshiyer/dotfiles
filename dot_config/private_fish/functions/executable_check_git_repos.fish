function check_git_repos --description "Report git repositories with uncommitted or unpushed changes"
    set -l script (path dirname (status filename))/check_git_repos.py
    $script $argv
end
