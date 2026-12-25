-- Options are automatically loaded before lazy.nvim startup
-- Default options that are always set: https://github.com/LazyVim/LazyVim/blob/main/lua/lazyvim/config/options.lua
-- Add any additional options here

-- Use bigger unicode characters to separate windows
vim.opt.fillchars = {
	horiz = "▬", -- normally '─', bold "━"
	horizup = "█", -- normally '┴', bold "┻"
	horizdown = "█", -- normally '┬', bold "┳"
	vert = "█", -- normally '│'
	vertleft = "█", -- normally '┤', bold "┫"
	vertright = "█", -- normally '├', bold "┣"
	verthoriz = "█", -- normally '┼', bold "╋"
}
vim.g.snacks_animate = false
vim.opt.laststatus = 2 -- statusline per window (creates horizontal separation)
