-- Keep Tree-sitter highlighting and add explicit semantic colors for TS/TSX.
local function semantic_colors()
    local colors = {
        class = '#A7DFEF',
        decorator = '#87E58E',
        enum = '#A7DFEF',
        enumMember = '#BAA0E8',
        ['function'] = '#87E58E',
        interface = '#A7DFEF',
        method = '#87E58E',
        namespace = '#FFBFA9',
        parameter = '#FFBFA9',
        property = '#BAA0E8',
        struct = '#A7DFEF',
        type = '#BCF4F5',
        typeParameter = '#A7DFEF',
        variable = '#F6F6F5',
    }

    for _, filetype in ipairs { 'typescript', 'typescriptreact', 'javascript', 'javascriptreact' } do
        for token, color in pairs(colors) do
            vim.api.nvim_set_hl(0, '@lsp.type.' .. token .. '.' .. filetype, { fg = color })
        end
    end
end

vim.api.nvim_create_autocmd('ColorScheme', {
    group = vim.api.nvim_create_augroup('reflow/semantic-colors', { clear = true }),
    callback = semantic_colors,
})
semantic_colors()
