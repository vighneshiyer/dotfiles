function sync_git_repos --description "Sync and check git repositories for out-of-date branches"
    set -l script (path dirname (status filename))/sync_git_repos.py
    $script $argv
end
