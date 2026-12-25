return {
  "nvim-treesitter/nvim-treesitter",
  opts = {
    -- Added to the parsers LazyVim already installs by default
    ensure_installed = { "cpp", "systemverilog" },
  },
}
