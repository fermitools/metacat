# The nodes for the dimension parse tree

import re, sys
import logging
from pyparsing import ParseResults

logger = logging.getLogger(__name__)

# from dimension_query.exc import DimParseTreeError


# use instead for standlone testing
class DimParseTreeError:
    pass


def is_set_level_node(tree):
    logging.debug(f"is_set_level_node( {tree.__class__} )")
    for t in [
        SetNode,
        DefinitionNode,
        MetaFilterNode,
        IsRelativeOfNode,
        WithNode,
        MetaDatasetNode,
    ]:
        if isinstance(tree, t):
            return True
    return False


def meta_render_dimensions_tree(tree):
    """Pretty print the dimensions tree"""
    lines = []
    line = []
    linelen = 0
    if not is_set_level_node(tree):
        line.append("files where")
        linelen += 12
    if tree is None:
        return ""
    for token in tree.meta_render():
        if not line:
            line.append(token)
            linelen += len(token)
        elif linelen + len(token) > 150:
            lines.append("".join(line))
            line = [token]
            linelen = len(token)
        else:
            # add spaces appropriately
            # there should be no space between ( and the following char
            # and no space between a char and a following )
            # plus if a token starts with space or the previous token ended with it we don't want to add any more
            lasttoken = line[-1]
            lastchar = lasttoken[-1]
            if not (
                token == ","
                or token == ")"
                or lasttoken == "("
                or token.startswith(" ")
                or lastchar == " "
            ):
                # prepend a space
                line.append(" ")
                linelen += 1
            line.append(token)
            linelen += len(token)
    if line:
        lines.append("".join(line))
    return " ".join(lines)


def render_dimensions_tree(tree):
    """Pretty print the dimensions tree"""
    lines = []
    line = []
    linelen = 0
    for token in tree.render():
        if not line:
            line.append(token)
            linelen += len(token)
        elif linelen + len(token) > 150:
            lines.append("".join(line))
            line = [token]
            linelen = len(token)
        else:
            # add spaces appropriately
            # there should be no space between ( and the following char
            # and no space between a char and a following )
            # plus if a token starts with space or the previous token ended with it we don't want to add any more
            lasttoken = line[-1]
            lastchar = lasttoken[-1]
            if not (
                token == ","
                or token == ")"
                or lasttoken == "("
                or token.startswith(" ")
                or lastchar == " "
            ):
                # prepend a space
                line.append(" ")
                linelen += 1
            line.append(token)
            linelen += len(token)
    if line:
        lines.append("".join(line))
    return " ".join(lines)


class NodeBase(object):
    def __init__(self):
        self.precedence = None
        self.nodes = []  # No children by default
        self.default_namespace = "mengel:"
        self._depth = None

    def __str__(self):
        return formatTree(self)

    def meta_render(self):
        raise NotImplementedError("%s.render" % self.__class__.__name__)

    def render(self):
        raise NotImplementedError("%s.render" % self.__class__.__name__)

    def __eq__(self, other):
        return NotImplemented

    def __hash__(self):
        return hash(tuple(self.nodes))

    def __ne__(self, other):
        return not (self == other)

    def get_name(self):
        return self.__class__.__name__


class NegatableNode(NodeBase):
    """Class for nodes which behave differently when negated"""

    negated = False

    def __hash__(self):
        return hash((self.nodes, self.negated))


class ListNodeBase(NodeBase):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(*tokens)

    def __init__(self, *nodes):
        NodeBase.__init__(self)
        self.nodes = list(nodes)
        self.negated = False

    def __str__(self):
        return formatTree(self)

    def __repr__(self):
        return "%s(%s)" % (self.__class__.__name__, self.nodes)

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return self.nodes == other.nodes

    def __hash__(self):
        return hash(tuple(self.nodes))


# set ops have left associativity; everything else is right
_associativity = {4: -1}


def _meta_infix_render(op, nodes, precedence):
    # render infix operator output, taking into account precedence and associativity
    tokens = []
    if op == "minus":
        op = "-"
    if op == "like":
        op = "~"
    for i, n in enumerate(nodes):
        if i > 0:
            yield op
        if n:
            r = n.meta_render()
        else:
            r = []
        associativity = _associativity.get(precedence, 0)
        addparens = _determine_needs_parens(i, n, precedence, associativity)
        if addparens:
            yield "("
        if op == "-" and not is_set_level_node(n):
             yield "files where"
        for t in r:
            yield t
        if addparens:
            yield ")"


def _infix_render(op, nodes, precedence):
    # render infix operator output, taking into account precedence and associativity
    tokens = []
    for i, n in enumerate(nodes):
        if i > 0:
            yield op
        r = n.render()
        associativity = _associativity.get(precedence, 0)
        addparens = _determine_needs_parens(i, n, precedence, associativity)
        if addparens:
            yield "("
        for t in r:
            yield t
        if addparens:
            yield ")"


def _determine_needs_parens(i, n, precedence, associativity):
    t1 = None
    if not n:
        return False
    if n.precedence is None or precedence is None:
        return False 
    else:
        t1 = precedence < n.precedence

    t2 = precedence == n.precedence and (
        associativity < 0 and i > 0 or associativity > 0 and i == 0
    )

    addparens = t1 or t2
    return addparens


class UnaryNode(NodeBase):
    """Base class for nodes with a single child"""

    def __init__(self):
        NodeBase.__init__(self)
        self.negated = False

    @property
    def nodes(self):
        return [self.node]

    @nodes.setter
    def nodes(self, newnodes):
        if newnodes:
            self.node = newnodes[0]


class BinaryOperatorNode(ListNodeBase):
    def meta_render(self):
        if len(self.nodes) > 1:
            return _meta_infix_render(self.op, self.nodes, self.precedence)
        elif len(self.nodes) == 1:
            return self.nodes[0].meta_render()
        else:
            return []

    def render(self):
        return _infix_render(self.op, self.nodes, self.precedence)

    def __eq__(self, other):
        rval = ListNodeBase.__eq__(self, other)
        return rval if rval is NotImplemented else rval and self.op == other.op

    def __hash__(self):
        return hash((self.op, tuple(self.nodes)))


class AndNode(BinaryOperatorNode):
    op = "and"
    precedence = 2


class OrNode(BinaryOperatorNode):
    op = "or"
    precedence = 3


class SetNode(BinaryOperatorNode, NegatableNode):
    precedence = 4

    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        # build up left associative tree
        tokens = list(reversed(tokens))
        left, op, right = tokens.pop(), tokens.pop(), tokens.pop()
        node = cls(op, left, right)
        while tokens:
            op, right = tokens.pop(), tokens.pop()
            if op != node.op:
                node = cls(op, node, right)
            else:
                node.nodes.append(right)
        return node

    def __init__(self, op, *nodes):
        BinaryOperatorNode.__init__(self, *nodes)
        self.op = op

    def __repr__(self):
        return "%s%s(%s %s)" % (
            ("Not" if self.negated else ""),
            self.__class__.__name__,
            self.op,
            self.nodes,
        )

    def __eq__(self, other):
        rval = BinaryOperatorNode.__eq__(self, other)
        return (
            rval if rval is NotImplemented else rval and self.negated == other.negated
        )

    def __hash__(self):
        return hash((BinaryOperatorNode.__hash__(self), self.negated))

    def meta_render(self):
        logging.debug("SetNode meta_render...")
        if self.negated:
            raise NotImplementedError("cannot negate set operations in Metacat")
        notnonelen = sum([1 for n in self.nodes if n])
        logging.debug(f"{notnonelen=}")
        if notnonelen == 0:
            return
        if notnonelen == 1:
            logging.debug(f"{self.nodes=}")
            if self.nodes[0]:
                logging.debug(f"meta_rendering {self.nodes[0]=}")
                if not is_set_level_node(self.nodes[0]):
                    yield "files where"
                for x in self.nodes[0].meta_render():
                    yield x
                return
            else:
                logging.debug(f"meta_rendering {self.nodes[1]=}")
                if not is_set_level_node(self.nodes[1]):
                    yield "files where"
                for x in self.nodes[1].meta_render():
                    yield x
                return
        # debugging
        # yield f"[{notnonelen=} {repr(self.nodes)}]"
        if self.op in ("union", "intersect", "intersection"):
            logging.debug("union or intersect case")
            if self.op in ("intersect", "intersection"):
                m_op = "join"
            else:
                m_op = self.op
            yield m_op
            yield "("
            cflag = False
            for n in self.nodes:
                if not n:
                    continue

                if cflag:
                    yield ","
                cflag = True
                if not is_set_level_node(n):
                    yield "files where"
                for t in n.meta_render():
                    yield t
            yield ")"
        else:
            for t in BinaryOperatorNode.meta_render(self):
                yield t

    def render(self):
        if self.negated:
            yield "not"
            yield "("
        for t in BinaryOperatorNode.render(self):
            yield t
        if self.negated:
            yield ")"


class WithNode(UnaryNode):
    precedence = 5

    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        # split the tokens into key:value pairs
        # combine lists together
        params = {}
        for k, v in zip(*[iter(tokens[1:])] * 2):
            k = k.lower()
            if isinstance(v, (list, tuple, set)):
                params.setdefault(k, set()).update(v)
            else:
                params[k] = v
        return cls(tokens[0], params)

    def __init__(self, node, params):
        self.node = node
        self.params = params
        self.negated = False
        for param, val in self.params.items():
            if isinstance(val, (list, tuple)):
                self.params[param] = set(val)

    def __repr__(self):
        return "%s(%s, %s)" % (self.__class__.__name__, self.node, self.params)

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return self.node == other.node and self.params == other.params

    def __hash__(self):
        return hash((self.node, tuple(self.params)))

    def format_params(self):
        # format the params for display
        r = []
        for k in sorted(self.params):
            v = self.params[k]
            if isinstance(v, (set, list)):
                v = "{%s}" % (", ".join(str(i) for i in v))
            else:
                v = str(v)
            r.append("%s=%s" % (k, v))
        return ", ".join(r)

    def meta_render(self):
        yield "("
        if not is_set_level_node(self.node):
            yield "files where"
        if self.node:
            for t in self.node.meta_render():
                yield t
        yield ")"
        # yield 'with'
        for k in sorted(self.params):
            v = self.params[k]
            if v is None:
                continue
            if isinstance(v, set):
                if not v:
                    continue
                v = ",".join(_quote_value(str(e)) for e in v)
            else:
                v = _quote_value(str(v))
            if k == 'offset':
                k = 'skip'
            yield "%s %s" % (k, v)

    def render(self):
        if self.node.precedence is not None and self.node.precedence >= self.precedence:
            yield "("
        for t in self.node.render():
            yield t
        if self.node.precedence is not None and self.node.precedence >= self.precedence:
            yield ")"
        yield "with"
        for k in sorted(self.params):
            v = self.params[k]
            if v is None:
                continue
            if isinstance(v, set):
                if not v:
                    continue
                v = ",".join(_quote_value(str(e)) for e in v)
            else:
                v = _quote_value(str(v))
            yield "%s %s" % (k, v)


class AvailabilityNode(NodeBase):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(*tokens)

    def __init__(self, *flags):
        NodeBase.__init__(self)
        self.flags = list(flags)

    def __str__(self):
        return "Availability(%s)" % ", ".join(self.flags)

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return self.flags == other.flags

    def __hash__(self):
        return hash(tuple(self.flags))

    def meta_render(self):
        return
        # for now, ignoring availability...
        # yield "availability:"
        # yield ",".join(_quote_value(v) for v in self.flags)

    def render(self):
        yield "availability:"
        yield ",".join(_quote_value(v) for v in self.flags)


class NotNode(UnaryNode):
    precedence = 1

    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(tokens[0])

    def __init__(self, node):
        self.node = node
        self.negated = False

    def __repr__(self):
        return "%s(%s)" % (self.__class__.__name__, self.node)

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            # if the other node has a negated attribute, invert our child
            # and compare them
            if isinstance(self.node, NegatableNode):
                from copy import copy

                thisnode = copy(self.node)
                thisnode.negated = not thisnode.negated
                return thisnode == other
            else:
                # else mismatched types
                return NotImplemented
        return self.node == other.node

    def __hash__(self):
        if isinstance(self.node, NegatableNode):
            from copy import copy

            thisnode = copy(self.node)
            thisnode.negated = not thisnode.negated
            return hash(thisnode)
        else:
            return hash(("not", self.node))

    def meta_render(self):
        if not self.node:
            return
        r = list(self.node.meta_render())
        if self.node.precedence is None:
            addparen = False
        else:
            addparen = self.precedence < self.node.precedence
        # yield "not"
        if addparen:
            yield "("
        for t in r:
            yield t
        if addparen:
            yield ")"

    def render(self):
        r = list(self.node.render())
        if self.node.precedence is None:
            addparen = False
        else:
            addparen = self.precedence < self.node.precedence
        yield "not"
        if addparen:
            yield "("
        for t in r:
            yield t
        if addparen:
            yield ")"


_quotechars = re.compile("[^0-9a-zA-Z_.+%?]")

_meta_quotechars = re.compile("[^0-9a-zA-Z_.]")

def _quote_value(val):
    """Determine if a value should be quoted
    (This function quotes more than is really necessary"""
    quote = None
    val = str(val)
    if "'" in val:
        quote = '"'
    elif val == "" or '"' in val or " " in val or _quotechars.search(val):
        quote = "'"

    if quote:
        return "%s%s%s" % (quote, val, quote)
    else:
        return val

def _meta_quote_value(val):
    """Determine if a value should be quoted
    (This function quotes more than is really necessary"""
    quote = None
    val = str(val)
    if "'" in val:
        quote = '"'
    elif val == "" or '"' in val or " " in val or _meta_quotechars.search(val):
        quote = "'"

    if quote:
        return "%s%s%s" % (quote, val, quote)
    else:
        return val


class DimNode(NegatableNode):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        if len(tokens) == 2:
            dim, value = tokens
            op = "="
        else:
            dim, op, value = tokens
        if isinstance(value, ParseResults):
            value = value.asList()
        return cls(dim, op, value)

    def __init__(self, dim, op, value):
        self.dim, self.op, self.value = dim, op.replace(" ", ""), value
        self.precedence = 0

        self.notmap = {
            "=": "!=",
            "!=": "=",
            "<": ">=",
            "<=": ">",
            ">=": "<",
            ">": "<=",
            "in": "not in",
            "notin": "in",
            "notlike": "~",
            "not in": "in",
            "not like": "~",
            "like": "!~",
        }

        # if an alias, update with the real name
        # from ..dimensions import get_dimension_name
        # self.dim = get_dimension_name(self.dim)

    # special constructor for a negated dim
    @classmethod
    def Negated(cls, dim, op, value):
        self = cls(dim, op, value)
        self.negated = True
        return self

    def __str__(self):
        if isinstance(self.value, list):
            val = "( " + ", ".join(self.value) + " )"
        else:
            val = self.value
        s = "%sDimension(%s %s %s)" % (
            ("Not" if self.negated else ""),
            self.dim,
            self.op,
            val,
        )
        return s

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return (
            (self.dim == other.dim)
            and (self.op == other.op)
            and (self.value == other.value)
            and (self.negated == other.negated)
        )

    def __hash__(self):
        if isinstance(self.value, list):
            v = tuple(self.value)
        else:
            v = self.value
        return hash((self.dim, self.op, v, self.negated))

    def meta_trans(self, name):
        name = re.sub(
            "^(data_stream|first_event|last_event|run_number|run_type|data_tier|end_time|event_count|file_content_status|file_format|file_partition|file_type|first_event_number|last_event_number|process_id|retired_date|runs|scope|start_time)$",
            "core.\\1",
            name,
        )
        name = re.sub("^(appl_name|application)$", "application.name", name)
        name = re.sub("^(family|version)$", "core.application.\\1", name)

        # map file_name, file_size
        name = re.sub("^user$", "creator", name)
        name = re.sub("^file_(name|size)$", "\\1", name)
        name = re.sub("^(create|update)_date$", "\\1d_timestamp", name)
        # this one is a parameter to the project filter, so don't dot-ify it
        #name = re.sub("^project_name$", "project.name", name)
        name = re.sub("^full_path$", "rucio.rse.paths[any]", name)
        name = re.sub("^tape_label$", "rucio.rses.tape_labels[any]", name)
        name = re.sub("^consumer$", "project.worker", name)
        name = re.sub("^consumer_process_id$", "project.worker", name)
        name = re.sub("^consumed_status$", "project.state", name)
        name = re.sub("^consumer_process_description$", "project.description", name)
        name = re.sub("^consumed_status$", "project.status", name)
        return name

    def meta_render(self):
        if isinstance(self.value, list):

            def _gen():
                i = iter(self.value)
                sep = " "
                yield "("  # mwm -- added parens
                for v in i:
                    yield sep
                    sep = ","
                    yield _meta_quote_value(v)
                yield ")"  # mwm -- added parens

            val = _gen()


        elif isinstance(self.value, NodeBase):
            val = self.value.meta_render()
        else:
            val = [_meta_quote_value(self.value)]

        if self.negated:
            op = self.notmap[self.op]
        else:
            op = self.op

        if (isinstance(self.value, list) or isinstance(self.value, RangeNode)) and op == "=":
            op = "in"

        if isinstance(self.value, str) and  "%" in self.value and op == "=":
            op = "~"

        if op == "like":
            op = "~"

        if op == "notlike":
            op = "!~"

        yield self.meta_trans(self.dim)
        yield op
        for v in val:
            if self.dim == 'consumed_status' and v in ('consumed','completed'):
                v = 'done'
            if op in ("~", "!~"):
                v = v.strip("'")
                yield f"'{v}'".replace('%','.*')
            else:
                yield v

    def render(self):
        if self.negated:
            yield "not"
        if isinstance(self.value, list):

            def _gen():
                i = iter(self.value)
                yield _quote_value(next(i))
                for v in i:
                    yield ","
                    yield _quote_value(v)

            val = _gen()
        elif isinstance(self.value, NodeBase):
            val = self.value.render()
        else:
            val = [_quote_value(self.value)]

        if self.op == "=":
            yield self.dim
            for v in val:
                yield v
        else:
            if self.op.startswith("not"):
                op = "not %s" % self.op[3:].strip()
            else:
                op = self.op
            yield self.dim
            yield op
            for v in val:
                yield v


class RangeNode(NodeBase):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(*tokens)

    def __init__(self, first, last):
        NodeBase.__init__(self)
        self.first, self.last = first, last

    def __str__(self):
        return "Range(%s to %s)" % (self.first, self.last)

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return self.first == other.first and self.last == other.last

    def __hash__(self):
        return hash((self.first, self.last))

    def render(self):
        yield "%s-%s" % (_quote_value(self.first), _quote_value(self.last))

    def meta_render(self):
        yield "%s:%s" % (_quote_value(self.first), _quote_value(self.last))


class DefinitionNode(NodeBase):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(tokens[0])

    def __init__(self, defname):
        NodeBase.__init__(self)
        self.defname = self.default_namespace + defname.replace("-", "_").replace("+","_")
        self.negated = False

    def __str__(self):
        return "Defname(%s)" % self.defname

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return self.defname == other.defname

    def __hash__(self):
        return hash(self.defname)

    def meta_render(self):
        yield "files selected by"
        yield self.defname

    def render(self):
        yield "defname:"
        yield self.defname


class MetaDatasetNode(NodeBase):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(tokens[0])

    def __init__(self, defname):
        NodeBase.__init__(self)
        self.defname = defname

    def __str__(self):
        return "MetaDatasetNode(%s)" % self.defname

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return self.defname == other.defname

    def __hash__(self):
        return hash(self.defname)

    def meta_render(self):
        logging.debug("MetaDatasetNode.meta_render() {self.defname=}")
        self.defname = self.defname.replace("+","_")
        yield "files from"
        if "%" in self.defname:
            yield "datasets matching"
        yield self.default_namespace + "snapshot_" + str(self.defname)

    def render(self):
        yield "snapshot_id"
        yield self.defname


class MetaFilterNode(NodeBase):
    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(tokens[0])

    def __init__(self, filter_name, filter_param_nodes, node, where_nodes, filter_int_values=[]):
        NodeBase.__init__(self)
        self.filter_name = filter_name
        self.filter_param_nodes = filter_param_nodes
        self.filter_int_values = filter_int_values
        self.nodes = []
        self.nodes.append(node)
        self.where_nodes = where_nodes

    def __str__(self):
        return "MetaFilterNode(%s, %s, %s, %s)" % (
            self.filter_name,
            str(self.filter_param_nodes),
            str(self.nodes),
            str(self.where_nodes),
        )

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return (
            self.filter_name == other.filter_name
            and self.filter_param_nodes == other.filter_param_nodes
            and self.nodes == other.nodes
        )

    def meta_render(self):
        logging.debug(f"MetaFilter.meta_render {self}")
        yield "filter"
        yield self.filter_name
        yield "("
        if self.filter_param_nodes:
            for t in self.filter_param_nodes.meta_render():
                if t in ("~", "in"):
                    t = "="
                yield t
        sep = ''
        if self.filter_int_values:
            for n in self.filter_int_values:
                yield sep + str(n)
                sep = ','
        yield ")"
        yield "("
        if self.nodes and self.nodes[0] and self.nodes[0].nodes:
            logging.debug(f"{self.nodes[0]=}\n{is_set_level_node(self.nodes[0])=}")
            if not is_set_level_node(self.nodes[0]):
                yield "files where"
            for t in self.nodes[0].meta_render():
                yield t
        else:
            logging.debug("emtpy filter subquery")
            # no non-location info in query, look at them all (shudder)...
            yield "files where name ~ '.*'"
        yield ")"
        if self.where_nodes:
            yield "where"
            for t in self.where_nodes.meta_render():
                yield t

    def render(self):
        return self.meta_render()


class IsRelativeOfNode(NegatableNode):
    precedence = 0  # always binds more tightly than its children

    @classmethod
    def fromTokens(cls, instr, loc, tokens):
        return cls(*tokens)

    def __init__(self, relation, subtree):
        NegatableNode.__init__(self)
        self.relation = relation
        self.subtree = subtree

    @property
    def nodes(self):
        return [self.subtree]

    @nodes.setter
    def nodes(self, newnodes):
        if newnodes:
            self.subtree = newnodes[0]
        else:
            self.subtree = None

    def __repr__(self):
        return "%s(%s, %s)" % (self.get_name(), self.relation, self.subtree)

    def get_name(self):
        return ("Not" if self.negated else "") + self.__class__.__name__

    def __eq__(self, other):
        if self.__class__ != other.__class__:
            return NotImplemented
        return (
            self.relation == other.relation
            and self.subtree == other.subtree
            and self.negated == other.negated
        )

    def __hash__(self):
        return hash((self.relation, self.subtree, self.negated))

    def meta_render(self):
        
        if not self.subtree:
            return

        multigenmap =  {"isancestorof":"isparentof", "isdescendantof": "ischildof"}
        if self.relation in multigenmap:
            self.relation = multigenmap[self.relation]
            depth = 4
        else:
            depth = 1
            
        if depth > 1:
            yield "union ("
        for i in range(1,depth+1):
            if i > 1:
                yield ","
            for j in range(i):
                yield {"ischildof": "children", "isparentof": "parents"}[self.relation]
                yield "("
            if not is_set_level_node(self.subtree):
                yield "files where"
            r = self.subtree.meta_render()
            if r:
                for t in r:
                    yield t
            for j in range(i):
                yield " )"
        if depth > 1:
            yield ")"

    def render(self):
        if self.negated:
            yield "not"
        yield "%s:( " % self.relation
        for t in self.subtree.render():
            yield t
        yield " )"


class ParseTreeVisitor(object):
    """Visitor base class for the AST"""

    def visit(self, node):
        # try:
        #    meth = self.__cache.get(node.__class__)
        # except AttributeError:
        #    meth = None
        #    self.__cache = {}
        meth = None
        if not meth:
            for cls in node.__class__.mro():
                meth_name = "visit_" + cls.__name__
                meth = getattr(self, meth_name, None)
                if meth:
                    break

            if not meth:
                meth = self.generic_visit

            # self.__cache[node.__class__] = meth
        return meth(node)

    def generic_visit(self, node):
        if hasattr(node, "nodes"):
            for c in node.nodes:
                self.visit(c)


class ParseTreeTransformer(ParseTreeVisitor):
    """Transform the syntax tree. In this case, each visitor must return the new value
    of the node, or None to delete it"""

    def __init__(self):
        # subclasses should set the modified flag if they change anything
        self.modified = False

    def generic_visit(self, node):
        if node and hasattr(node, "nodes") and node.nodes:
            newnodes = [self.visit(c) for c in node.nodes]
            if newnodes:
                node.nodes = [c for c in newnodes if c is not None]
        return node


class MetaCatTransformer(ParseTreeTransformer):

    def __init__(self):
        self.node_path = []
        self.rse_terms = []
        self.def_terms = []
        self.nth_term = None
        self.snapshot_terms = []
        self.proj_id_term = None
        self.proj_terms = []
        self.parentage_terms = []
        self.ptdepth = 0
        self.rse_dims = {
            "full_path",
            "tape_label",
        }
        self.projname_dims = {
            "project_description",
            "project_id",
            "project_name",
        }
        self.proj_dims = {
            "consumed_status",
            "consumer",
            "consumer_process_description",
            "consumer_process_id",
        }
        self.snapshot_dims = {
            "dataset_def_id",
            "dataset_def_name",
            "def_snapshot",
            "snapshot_id",
            "snapshot_for_project_name",
            "snapshot_for_project_id",
            "dataset_def_name_newest_snapshot",
        }

    def allsets(self, offset=0):
        for n in self.node_path[: self.ptdepth - offset]:
            if not is_set_level_node(n):
                return False
        return True

    def parent_sets(self, offset=0):
        logging.debug(
            f"parent_sets: {self.ptdepth=} {[x.__class__ for x in self.node_path]}"
        )
        if self.ptdepth < 2:
            return True
        res = is_set_level_node(self.node_path[self.ptdepth - 2])
        logging.debug(f"parent_sets: returning {res}")
        return res

    def setboundary(self):
        if self.ptdepth > 0:
            tree = self.node_path[self.ptdepth - 1]
            subtree = self.node_path[self.ptdepth]
            if is_set_level_node(tree) and not is_set_level_node(subtree):
                return True
        elif self.ptdepth == 0 and not is_set_level_node(self.node_path[0]):
            logging.debug("toplevel non-set but zero")
            return True
        return False

    def visit(self, node):
        # bookkeeping...
        if not node:
            return
        if len(self.node_path) == self.ptdepth:
            self.node_path.append(node)
        else:
            self.node_path[self.ptdepth] = node
        node._depth = self.ptdepth
        self.ptdepth = self.ptdepth + 1

        orflag = False
        if hasattr(node,"op") and node.op == "or":
            # necessary but not sufficient...
            orflag = True

        logging.debug(f"visiting {self.ptdepth=} {node=}")
        # actually visit
        node = ParseTreeTransformer.visit(self, node)
        # bookkeeping
        self.ptdepth = self.ptdepth - 1
        logging.debug(f"filtered to: {node}")

        if self.setboundary():

            logging.debug(f"set hoisting:")
            logging.debug(f"{orflag=} {self.ptdepth=}")
            logging.debug(f"{self.parentage_terms=}")
            logging.debug(f"{self.snapshot_terms=}")

            if self.parentage_terms:
                node = SetNode("intersection" if orflag else "union", node, *self.parentage_terms)

            if self.snapshot_terms:
                if len(self.snapshot_terms) == 1:
                    n1 = MetaDatasetNode(self.snapshot_terms[0].value)
                else:
                    n1 = SetNode(
                        "union" if orflag else "intersection",
                        *[MetaDatasetNode(n.value) for n in self.snapshot_terms],
                    )
                node = SetNode("union" if orflag else "intersect", n1, node)

            if self.def_terms:
                # xxx this currently assumes defname:whatever is and-ed
                # or similar; need a separate list of or-ed ones that
                # we would combine with "union" if needed...
                self.def_terms.append(node)
                node = SetNode("union" if orflag else "intersect", *self.def_terms)
                self.def_terms = []

        if self.ptdepth == 0:
            # now add hoisted subtrees..
            logging.debug(f"filter hoisting:")
            logging.debug(f"{self.proj_terms=}")
            logging.debug(f"{self.rse_terms=}")
            if self.proj_terms:
                self.modified = True
                if not self.proj_id_term:
                    # if consumer_id mentioned but no project_name, make
                    # it the project lookup term
                    if self.proj_terms[0].dim in  ('consumer_id','consumer_process_id'):
                        self.proj_id_term = DimNode( self.proj_terms[0].dim, self.proj_terms[0].op, self.proj_terms[0].value[0])
                if len(self.proj_terms) > 1:
                    pt = OrNode(*self.proj_terms) if orflag else  AndNode(*self.proj_terms)
                elif len(self.proj_terms) == 1:
                    pt = self.proj_terms[0]
                self.proj_terms = []
                node = MetaFilterNode(
                    "data_dispatcher_project", self.proj_id_term, node, pt
                )
            if self.rse_terms:
                self.modified = True
                if len(self.rse_terms) > 1:
                    rt = OrNode(*self.rse_terms) if orflag else AndNode(*self.rse_terms)
                elif len(self.rse_terms) == 1:
                    rt = self.rse_terms[0]
                self.rse_terms = []
                node = MetaFilterNode("rucio_replicas", None, node, rt)
            if self.nth_term:
                node = MetaFilterNode(
                    "every_nth", None, node, None, filter_int_values = [self.nth_term, 1]
                )


        return node

    def visit_NotNode(self, node):
        node.node.negated = not node.node.negated
        return self.visit(node.node)


    def _is_dimlist(self, nodes, dimlist):
        for i in range(len(dimlist)):
            if not isinstance(nodes[i], DimNode) or nodes[i].dim != dimlist[i]:
                logging.debug("_is_dimlist returning False")
                return False
        return True

    def visit_AndNode(self, node):

        # special case:
        #        snapshot_id 12082 
        #    and snapshot_file_number >= 599 
        #    and snapshot_file_number <= 797
        # make it snapshot id 12082 with offset 599 limit 198
        if ( node.nodes and 
             len(node.nodes) == 3 and 
             self._is_dimlist(
                node.nodes, 
                [
                    "snapshot_id",
                    "snapshot_file_number",
                    "snapshot_file_number"
                ]
             )
          ):
            if node.nodes[1].op == ">=" and node.nodes[2].op == "<=":
                low = int(node.nodes[1].value)
                nvals = int(node.nodes[2].value) - low
            else:
                low = int(node.nodes[2].value)
                nvals = int(node.nodes[1].value) - low
            node = WithNode( node.nodes[0], {"offset":low, "limit":nvals})
            return self.visit(node)

        setconvert = any([ is_set_level_node(n) for n in node.nodes])
        if setconvert:
            node = SetNode("union" if node.negated else "intersection", *node.nodes )
            return self.visit(node)

        if node.negated:
            for n in node.nodes:
                n.negated = not n.negated
            node = OrNode(*node.nodes)
            # print(f"vist_AndNode converted to {node}", file=sys.stderr)

        nn = []
        for i, n in enumerate(node.nodes):
            vni = self.visit(node.nodes[i])
            if vni:
                nn.append(vni)

        if not nn:
            return None
        elif len(nn) == 1:
            return nn[0]
        else:
            node.nodes = nn
            return node

    def visit_OrNode(self, node):
        setconvert = any([ is_set_level_node(n) for n in node.nodes])

        if setconvert:
            node = SetNode("intersection" if node.negated else "union", *node.nodes )
            return self.visit(node)

        if node.negated:
            # DeMorgan is my friend...
            for n in node.nodes:
                n.negated = not n.negated
            node = AndNode(*node.nodes)
            # print(f"vist_OrNode converted to {node}", file=sys.stderr)


        nn = []
        for i, n in enumerate(node.nodes):
            vni = self.visit(node.nodes[i])
            if vni:
                nn.append(vni)

        if not nn:
            return None
        elif len(nn) == 1:
            return nn[0]
        else:
            node.nodes = nn
            return node

    def visit_DimNode(self, node):
        # if self.allsets():
        #   return node
        if node.dim in self.projname_dims:
            # two parter:
            # 1) save term for argument to data_dispatcher filter
            # 2) have as base files from snapshot for the project
            
            self.modified = True
            self.proj_id_term = node
            if isinstance(node.value, list):
                node.value = [x.replace("+","_") for x in node.value]
                vlist = node.value
            else:
                node.value = node.value.replace("+","_")
                vlist = [node.value]
            for v in vlist:
                node2 = DimNode(node.dim, "=", "for_project_" + str(v))
                logging.debug(f"snapshot dim pushed up: {repr(node)}")
                self.snapshot_terms.append(node2)
            return None

        if node.dim in self.proj_dims:
            self.modified = True
            self.proj_terms.append(node)
            return None

        if node.dim in self.rse_dims:
            logging.debug(f"handling {node}: should be returning None")
            self.modified = True
            self.rse_terms.append(node)
            return None
        if node.dim in self.snapshot_dims:
            self.modified = True
            logging.debug(f"snapshot dim pushed up: {repr(node)}")
            self.snapshot_terms.append(node)
            return None
        return node

    def visit_WithNode(self, node):
        if "stride" in node.params:
              self.nth_term = node.params["stride"]
              del node.params["stride"]
        if "availability" in node.params:
              # currently just ignoring... could add it to the rse terms..
              # once the rse filter has a check
              del node.params["availability"]

        return WithNode(self.visit(node.node), node.params)

    def visit_DefinitionNode(self, node):
        if self.parent_sets():
            return node
        self.def_terms.append(node)
        return None

    def visit_IsRelativeOfNode(self, node):
        if not node.subtree:
            return None
        # propogate negation through the parentage
        if node.negated:
            node.subtree.negated = not node.subtree.negated
            self.negated = False

        node = IsRelativeOfNode(node.relation, self.visit(node.subtree))
        if self.parent_sets():
            logging.debug(f"expanding here: {repr(node)}")
            return node
        else:
            logging.debug(f"bumping up: {repr(node)}")
            self.parentage_terms.append(
                IsRelativeOfNode(node.relation, self.visit(node.subtree))
            )
            return None


class MetaCatTransformerPart2(ParseTreeTransformer):
    """clean up weirdness sometimes generated by MetaCatTransformer..."""

    def __init__(self):
        pass

    def isempty(self, n):
        if n == None:
            return True
        # if len(n.nodes) == 0:
        #    return True
        if len(n.nodes) == 1:
            return self.isempty(n.nodes[0])

    def visit_SetNode(self, node):
        # clean up:
        #  join (files where pred1, filter rucio_replicas () () where pred2 )
        # hang the first part (tohang) in the second parens of the second part
        # (hangunder) yielding:
        #  filter rucio_replicas () (files where pred1) where pred2 )
        # and similar

        logging.debug(f"visit_SetNode: here, {repr(node.nodes)}")
        hangunder = None
        tohang = None
        i = 0
        for n in node.nodes:
            if isinstance(n, MetaFilterNode) and self.isempty(n.nodes[0]):
                hangunder = n
                hangunderslot = i
            if not isinstance(n, MetaFilterNode):
                tohang = n
                tohangslot = i
            i = i + 1
            if hangunder and tohang:
                break


        if hangunder and tohang:
            self.modified = True
            hangunder.nodes[0] = tohang
            if len(node.nodes) == 2:
                return hangunder
            else:
                del node.nodes[tohangslot]

        for rep in range(4):
            for i  in range(len(node.nodes)):
                # collapse union( union (...)) etc
                if is_set_level_node(node.nodes[i]) and hasattr(node.nodes[i],'op') and  node.nodes[i].op == node.op:
                    self.modified = True
                    node.nodes.extend(node.nodes[i].nodes)
                    del node.nodes[i] 

        # fix 'join(files something, files where)'
        if (
            node.op in  ("intersect", "intersection")
            and isinstance(node.nodes[1], BinaryOperatorNode)
            and not node.nodes[1].nodes
        ):
            node = node.nodes[0]

        if node.op in ("intersect", "intersection") and isinstance(node.nodes[1], IsRelativeOfNode):
            if node.nodes[1].subtree == None:
                node = node.nodes[0]

        return node

    def visit_NotNode(self, node):
        # in case the above missed any
        node.node.negated = not node.node.negated
        return self.visit(node.node)


def _indenter(func):
    def wrapper(self, node):
        self.level += 1
        try:
            result = func(self, node)
            if self.level > 1:
                result = ["  " + r for r in result]
        finally:
            self.level -= 1
        return result

    return wrapper


class TreeFormatter(ParseTreeVisitor):
    """Format the parse tree, indenting the nodes appropriately"""

    def __init__(self):
        self.level = 0

    @_indenter
    def generic_visit(self, node):
        return str(node).split("\n")

    @_indenter
    def visit_SetNode(self, node):
        result = ["%s(%s)" % (node.get_name(), node.op)]
        for n in node.nodes:
            result.extend(self.visit(n))
        return result

    @_indenter
    def visit_ListNodeBase(self, node):
        result = [node.get_name()]
        for n in node.nodes:
            result.extend(self.visit(n))
        return result

    @_indenter
    def visit_NotNode(self, node):
        result = [node.get_name()]
        result.extend(self.visit(node.node))
        return result

    @_indenter
    def visit_IsRelativeOfNode(self, node):
        result = [node.get_name() + "(%s)" % node.relation]
        result.extend(self.visit(node.subtree))
        return result

    @_indenter
    def visit_WithNode(self, node):
        result = ["%s(%s)" % (node.get_name(), node.format_params())]
        result.extend(self.visit(node.node))
        return result


def formatTree(tree):
    formatter = TreeFormatter()
    return " ".join(formatter.visit(tree))


def SAM_query_to_MetaCat(dims):
    import query_converter.parser as parser

    t = parser.parse_string(dims)
    # logging.debug("parse tree: ", str(t), "\n\n")
    # logging.debug("-------------------")
    mt = MetaCatTransformer().visit(t)
    mt = MetaCatTransformerPart2().visit(mt)
    # logging.debug("meta tree: ", str(mt), "\n\n")
    meta = meta_render_dimensions_tree(mt)
    return meta


__all__ = [
    "DimNode",
    "WithNode",
    "NotNode",
    "AndNode",
    "OrNode",
    "SetNode",
    "IsRelativeOfNode",
    "AvailabilityNode",
    "RangeNode",
    "DefinitionNode",
    "ParseTreeVisitor",
    "ParseTreeTransformer",
    "DimParseTreeError",
    "formatTree",
    "render_dimensions_tree",
    "meta_render_dimensions_tree",
    "MetaCatTransformer",
    "MetaCatTransformerPart2",
    "SAM_query_to_MetaCat",
]
